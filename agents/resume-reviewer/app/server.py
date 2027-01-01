import logging

from bson import ObjectId
from fastapi import FastAPI, HTTPException, Path, UploadFile

from .db.collections.files import FileSchema, files_collection
from .queue.q import q
from .queue.workers import process_file
from .utils.file import UploadValidationError, cleanup_file, save_upload_file

logger = logging.getLogger(__name__)

app = FastAPI()


@app.get("/")
def hello():
    return {"status": "healthy"}


@app.get("/{id}")
async def get_file_by_id(id: str = Path(..., description="ID of the file")):
    db_file = await files_collection.find_one({"_id": ObjectId(id)})
    return {
        "_id": str(db_file["_id"]),
        "name": db_file["name"],
        "status": db_file["status"],
        "result": db_file["result"] if "result" in db_file else None,
    }


@app.post("/upload")
async def upload_file(file: UploadFile):
    try:
        saved_path, _, display_name = await save_upload_file(file)
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    try:
        db_files = await files_collection.insert_one(
            document=FileSchema(
                name=display_name,
                status="saving",
            )
        )
    except Exception as exc:
        cleanup_file(saved_path)
        raise HTTPException(
            status_code=500,
            detail="Failed to create file record.",
        ) from exc

    try:
        q.enqueue(process_file, str(db_files.inserted_id), str(saved_path))
    except Exception as exc:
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

    try:
        await files_collection.update_one(
            {"_id": db_files.inserted_id},
            {"$set": {"status": "queued"}},
        )
    except Exception:
        logger.warning(
            "Failed to update status to queued for file %s; job is already enqueued",
            db_files.inserted_id,
            exc_info=True,
        )

    return {"file_id": str(db_files.inserted_id)}
