from fastapi import APIRouter, UploadFile, File, Depends
from sqlalchemy.orm import Session
from backend.fastapi_app.core.database import get_db
from backend.fastapi_app.models import MediaAttachment
from uuid import uuid4
import shutil
import os

router = APIRouter(prefix="/media", tags=["Media"])

UPLOAD_FOLDER = "uploads"

@router.post("/")
def upload_media(
    message_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    file_path = f"{UPLOAD_FOLDER}/{uuid4()}_{file.filename}"

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    media = MediaAttachment(
        id=uuid4(),
        message_id=message_id,
        file_url=file_path,
        file_type=file.content_type
    )

    db.add(media)
    db.commit()
    db.refresh(media)

    return media
