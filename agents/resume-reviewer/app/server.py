from bson import ObjectId
from fastapi import FastAPI, HTTPException, Path, UploadFile

from .db.collections.files import FileSchema, files_collection
from .queue.q import q
from .queue.workers import process_file
from .utils.file import UploadValidationError, cleanup_file, save_upload_file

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
        q.enqueue(process_file, str(db_files.inserted_id), str(saved_path))
        await files_collection.update_one(
            {"_id": db_files.inserted_id},
            {"$set": {"status": "queued"}},
        )
    except Exception as exc:
        cleanup_file(saved_path)
        raise HTTPException(
            status_code=500,
            detail="Failed to queue uploaded file for processing.",
        ) from exc

    return {"file_id": str(db_files.inserted_id)}
