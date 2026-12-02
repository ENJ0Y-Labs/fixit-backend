import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import _require_csrf, current_user
from app.core.config import get_settings
from app.db.session import get_db_session
from app.models.user import User
from app.services.notifications import create_notification
from app.services.uploads import (
    create_upload,
    get_public_provider_avatar,
    get_upload_for_user,
    list_uploads_for_user,
    upload_path,
)

router = APIRouter(tags=["Uploads"])
MAX_CHUNK_SIZE = 1024 * 1024


@router.post("/uploads", status_code=201)
async def post_upload(
    request: Request,
    user: Annotated[User, Depends(current_user)],
    purpose: str = Form(...),
    job_id: uuid.UUID | None = Form(default=None, alias="jobId"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db_session),
):
    _require_csrf(request, db, user)
    settings = get_settings()
    content = bytearray()
    while chunk := await file.read(MAX_CHUNK_SIZE):
        content.extend(chunk)
        if len(content) > settings.upload_max_bytes:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "UPLOAD_TOO_LARGE",
                    "message": "The file exceeds the upload size limit.",
                },
            )
    record = create_upload(
        db,
        user,
        purpose=purpose,
        filename=file.filename or "",
        content_type=file.content_type or "",
        content=bytes(content),
        job_id=job_id,
    )
    if purpose == "PROVIDER_DOCUMENT":
        admins = list(
            db.scalars(
                select(User).where(
                    User.role == "admin", User.is_active.is_(True)
                )
            )
        )
        for admin in admins:
            create_notification(
                db,
                admin,
                event_type="PROVIDER_DOCUMENT_UPLOADED",
                title="Provider document uploaded",
                body=(
                    f"A provider uploaded {record.original_filename} for verification."
                ),
                resource_url=f"/providers/{user.id}/verification",
            )
    return {
        "data": {
            "id": str(record.id),
            "purpose": record.purpose,
            "filename": record.original_filename,
            "contentType": record.content_type,
            "sizeBytes": record.size_bytes,
            "url": f"/api/v1/uploads/{record.id}",
            "createdAt": record.created_at.isoformat(),
        }
    }


@router.get("/uploads")
def list_my_uploads(
    user: Annotated[User, Depends(current_user)],
    job_id: uuid.UUID | None = Query(default=None, alias="jobId"),
    purpose: str | None = Query(default=None),
    db: Session = Depends(get_db_session),
):
    records = list_uploads_for_user(db, user, job_id=job_id, purpose=purpose)
    return {
        "data": {
            "items": [
                {
                    "id": str(item.id),
                    "purpose": item.purpose,
                    "filename": item.original_filename,
                    "contentType": item.content_type,
                    "sizeBytes": item.size_bytes,
                    "url": f"/api/v1/uploads/{item.id}",
                    "createdAt": item.created_at.isoformat(),
                }
                for item in records
            ]
        }
    }


@router.get("/uploads/{upload_id}")
def get_private_upload(
    upload_id: uuid.UUID,
    user: Annotated[User, Depends(current_user)],
    db: Session = Depends(get_db_session),
):
    record = get_upload_for_user(db, user, upload_id)
    return FileResponse(
        upload_path(record),
        media_type=record.content_type,
        filename=record.original_filename,
        content_disposition_type=(
            "inline" if record.content_type.startswith("image/") else "attachment"
        ),
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/public/uploads/{upload_id}")
def get_public_profile_image(
    upload_id: uuid.UUID,
    db: Session = Depends(get_db_session),
):
    record = get_public_provider_avatar(db, upload_id)
    return FileResponse(
        upload_path(record),
        media_type=record.content_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )
