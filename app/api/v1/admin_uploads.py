import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import require_role
from app.db.session import get_db_session
from app.models.upload import Upload
from app.models.user import User

router = APIRouter(prefix="/admin", tags=["Admin uploads"])
AdminUser = Annotated[User, Depends(require_role("admin"))]


@router.get("/providers/{provider_id}/documents")
def provider_documents(
    provider_id: uuid.UUID,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    provider = db.get(User, provider_id)
    if not provider or provider.role != "provider":
        raise HTTPException(
            status_code=404,
            detail={
                "code": "PROVIDER_NOT_FOUND",
                "message": "Provider was not found.",
            },
        )
    uploads = list(
        db.scalars(
            select(Upload)
            .where(
                Upload.owner_id == provider_id,
                Upload.purpose == "PROVIDER_DOCUMENT",
            )
            .order_by(Upload.created_at.desc(), Upload.id.desc())
        )
    )
    return {
        "data": {
            "items": [
                {
                    "id": str(item.id),
                    "filename": item.original_filename,
                    "contentType": item.content_type,
                    "sizeBytes": item.size_bytes,
                    "downloadUrl": f"/api/v1/uploads/{item.id}",
                    "createdAt": item.created_at.isoformat(),
                }
                for item in uploads
            ]
        }
    }
