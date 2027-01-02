import asyncio
import logging
from tempfile import SpooledTemporaryFile
from contextlib import asynccontextmanager, suppress

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import FastAPI, HTTPException, Path, UploadFile
from pymongo.errors import PyMongoError
from rq import Callback
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .db.collections.files import (
    JOB_STATUS_QUEUED,
    JOB_STATUS_SAVING,
    FileSchema,
    files_collection,
)
from .queue.q import q
from .queue.workers import get_job_lease_seconds, handle_job_failure, process_file, reconcile_stale_jobs
from .utils.file import (
    UploadValidationError, cleanup_file, get_max_upload_size, save_upload_file,
)

logger = logging.getLogger(__name__)

# Multipart boundaries and part headers need a bounded allowance in addition
# to the PDF size itself. Limit the entire body before FastAPI parses it.
MULTIPART_OVERHEAD_BYTES = 64 * 1024
BODY_CHUNK_BYTES = 64 * 1024


class UploadRequestLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"].rstrip("/") != "/upload"
        ):
            await self.app(scope, receive, send)
            return

        limit = get_max_upload_size() + MULTIPART_OVERHEAD_BYTES

        async def reject(status: int, detail: str):
            await JSONResponse({"detail": detail}, status_code=status)(
                scope, receive, send
            )

        lengths = [
            value for name, value in scope["headers"] if name == b"content-length"
        ]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit():
                await reject(400, "Invalid Content-Length.")
                return
            # Avoid converting an unbounded decimal string to an integer.
            digits = lengths[0].lstrip(b"0") or b"0"
            if len(digits) > len(str(limit)) or int(digits) > limit:
                await reject(413, "Upload request exceeds the maximum allowed size.")
                return

        # Use a bounded temporary spool so chunked requests and false/missing
        # Content-Length cannot reach the multipart parser before validation.
        with SpooledTemporaryFile(max_size=BODY_CHUNK_BYTES) as body:
            total = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                total += len(chunk)
                if total > limit:
                    await reject(413, "Upload request exceeds the maximum allowed size.")
                    return
                body.write(chunk)
                if not message.get("more_body", False):
                    break

            body.seek(0)
            remaining = total
            replay_finished = False

            async def replay():
                nonlocal remaining, replay_finished
                if replay_finished:
                    return await receive()
                chunk = body.read(BODY_CHUNK_BYTES)
                remaining -= len(chunk)
                replay_finished = remaining == 0
                return {"type": "http.request", "body": chunk, "more_body": not replay_finished}

            await self.app(scope, replay, send)


async def _reconcile_processing_jobs():
    while True:
        try:
            await reconcile_stale_jobs()
        except Exception:
            logger.warning("Could not reconcile expired processing jobs", exc_info=True)
        await asyncio.sleep(min(30.0, get_job_lease_seconds() / 2))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_reconcile_processing_jobs())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(lifespan=lifespan)
app.add_middleware(UploadRequestLimit)


@app.get("/")
def hello():
    return {"status": "healthy"}


@app.get("/{id}")
async def get_file_by_id(id: str = Path(..., description="ID of the file")):
    try:
        object_id = ObjectId(id)
    except InvalidId as exc:
        raise HTTPException(status_code=400, detail="Invalid file ID.") from exc

    try:
        db_file = await files_collection.find_one({"_id": object_id})
    except PyMongoError as exc:
        logger.warning("Database error while fetching file %s", id, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="Database service unavailable.",
        ) from exc
    except Exception as exc:
        logger.warning("Unexpected error while fetching file %s", id, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve file record.",
        ) from exc

    if db_file is None:
        raise HTTPException(status_code=404, detail="File not found.")

    return {
        "_id": str(db_file["_id"]),
        "name": db_file["name"],
        "status": db_file["status"],
        "stage": db_file.get("stage"),
        "result": db_file.get("result"),
        "error": db_file.get("error"),
        "attempts": db_file.get("attempts", 0),
    }


@app.post("/upload")
async def upload_file(file: UploadFile):
    try:
        saved_path, _, display_name = await save_upload_file(file)
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    record_id = ObjectId()
    try:
        db_files = await files_collection.insert_one(
            document={
                "_id": record_id,
                **FileSchema(
                    name=display_name,
                    status=JOB_STATUS_SAVING,
                    result=None,
                    stage=JOB_STATUS_SAVING,
                    error=None,
                    attempts=0,
                ),
            }
        )
    except asyncio.CancelledError:
        # The insert may already have reached MongoDB even though this task
        # was cancelled before receiving its acknowledgement.
        cleanup_file(saved_path)
        try:
            await files_collection.delete_one({"_id": record_id, "status": JOB_STATUS_SAVING})
        except Exception:
            logger.warning("Could not remove cancelled upload record %s", record_id, exc_info=True)
        raise
    except Exception as exc:
        cleanup_file(saved_path)
        raise HTTPException(
            status_code=500,
            detail="Failed to create file record.",
        ) from exc

    # A deterministic RQ ID lets us distinguish a failed enqueue from
    # a committed enqueue whose acknowledgement was lost.
    job_id = f"resume-{db_files.inserted_id}"
    try:
        q.enqueue(
            process_file,
            str(db_files.inserted_id),
            str(saved_path),
            job_id=job_id,
            on_failure=Callback(handle_job_failure),
        )
    except Exception as exc:
        try:
            stored_job = q.fetch_job(job_id)
        except Exception:
            # Redis is unreachable: preserve the input and record because a
            # worker may already have the job. Never guess that it is absent.
            logger.warning("Queue outcome is unknown for %s", job_id, exc_info=True)
            raise HTTPException(
                status_code=503, detail="Unable to confirm uploaded file was queued."
            ) from exc
        if stored_job is None:
            cleanup_file(saved_path)
            try:
                await files_collection.delete_one({"_id": db_files.inserted_id})
            except Exception:
                logger.warning(
                    "Failed to delete orphaned file record %s after queue failure",
                    db_files.inserted_id,
                    exc_info=True,
                )
            raise HTTPException(
                status_code=500,
                detail="Failed to queue uploaded file for processing.",
            ) from exc
        logger.warning("Recovered stored job %s after queue acknowledgement failure", job_id)

    try:
        await files_collection.update_one(
            {"_id": db_files.inserted_id, "status": JOB_STATUS_SAVING},
            {"$set": {"status": JOB_STATUS_QUEUED, "stage": JOB_STATUS_QUEUED}},
        )
    except Exception:
        logger.warning(
            "Failed to update status to queued for file %s; job is already enqueued",
            db_files.inserted_id,
            exc_info=True,
        )

    return {"file_id": str(db_files.inserted_id)}

