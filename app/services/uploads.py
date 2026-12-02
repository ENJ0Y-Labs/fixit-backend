import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.customer import Job
from app.models.profile import AdminProfile, CustomerProfile, ProviderProfile
from app.models.upload import Upload
from app.models.user import User

ALLOWED_SIGNATURES = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
    "application/pdf": (b"%PDF-",),
}
ALLOWED_PURPOSES = {"PROFILE_IMAGE", "PROVIDER_DOCUMENT", "JOB_IMAGE"}


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message},
    )


def validate_upload(
    purpose: str, content_type: str, filename: str, content: bytes
) -> None:
    if purpose not in ALLOWED_PURPOSES:
        raise _error(
            422, "UPLOAD_PURPOSE_INVALID", "Choose a supported upload purpose."
        )
    if content_type not in ALLOWED_SIGNATURES:
        raise _error(
            415,
            "UPLOAD_TYPE_UNSUPPORTED",
            "Only PDF, JPEG, PNG, and WebP files are accepted.",
        )
    if not filename or len(filename) > 255:
        raise _error(422, "UPLOAD_FILENAME_INVALID", "The filename is invalid.")
    signatures = ALLOWED_SIGNATURES[content_type]
    if not any(content.startswith(signature) for signature in signatures):
        raise _error(
            415,
            "UPLOAD_CONTENT_INVALID",
            "The file content does not match its declared type.",
        )
    if content_type == "image/webp" and content[8:12] != b"WEBP":
        raise _error(
            415, "UPLOAD_CONTENT_INVALID", "The file is not a valid WebP image."
        )
    if purpose == "PROVIDER_DOCUMENT" and content_type not in {
        "application/pdf",
        "image/jpeg",
        "image/png",
    }:
        raise _error(
            415,
            "UPLOAD_TYPE_UNSUPPORTED",
            "Provider documents must be PDF, JPEG, or PNG.",
        )


def _profile_for(db: Session, user: User):
    model = {
        "customer": CustomerProfile,
        "provider": ProviderProfile,
        "admin": AdminProfile,
    }.get(user.role)
    return db.get(model, user.id) if model else None


def create_upload(
    db: Session,
    user: User,
    *,
    purpose: str,
    filename: str,
    content_type: str,
    content: bytes,
    job_id: uuid.UUID | None = None,
) -> Upload:
    settings = get_settings()
    if len(content) > settings.upload_max_bytes:
        raise _error(413, "UPLOAD_TOO_LARGE", "The file exceeds the upload size limit.")
    validate_upload(purpose, content_type, filename, content)

    if purpose == "PROVIDER_DOCUMENT" and user.role != "provider":
        raise _error(
            403,
            "UPLOAD_FORBIDDEN",
            "Only providers can upload verification documents.",
        )
    if purpose == "JOB_IMAGE":
        if not job_id:
            raise _error(422, "JOB_REQUIRED", "A job ID is required for job images.")
        job = db.scalar(select(Job).where(Job.id == job_id))
        if not job:
            raise _error(404, "JOB_NOT_FOUND", "The job was not found.")
        if user.role == "customer" and job.customer_id != user.id:
            raise _error(
                403, "UPLOAD_FORBIDDEN", "You cannot attach images to this job."
            )
        if user.role == "provider" and job.accepted_provider_id != user.id:
            raise _error(
                403,
                "UPLOAD_FORBIDDEN",
                "Only the assigned provider can attach job images.",
            )
        if user.role not in {"customer", "provider"}:
            raise _error(
                403,
                "UPLOAD_FORBIDDEN",
                "This account cannot attach job images.",
            )
    elif job_id is not None:
        raise _error(
            422,
            "JOB_NOT_ALLOWED",
            "A job ID is only valid for job images.",
        )

    if purpose == "PROFILE_IMAGE":
        if content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise _error(
                415,
                "UPLOAD_TYPE_UNSUPPORTED",
                "Profile images must be JPEG, PNG, or WebP.",
            )
        profile = _profile_for(db, user)
        if not profile:
            raise _error(404, "PROFILE_NOT_FOUND", "The account profile was not found.")

    upload_id = uuid.uuid4()
    storage_key = upload_id.hex
    root = Path(settings.upload_storage_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    destination = root / storage_key
    safe_filename = filename.replace("\\", "/").split("/")[-1]
    safe_filename = re.sub(r"[\r\n\x00]", "", safe_filename)[:255]

    try:
        with destination.open("xb") as file:
            os.chmod(destination, 0o600)
            file.write(content)
        record = Upload(
            id=upload_id,
            owner_id=user.id,
            job_id=job_id,
            purpose=purpose,
            original_filename=safe_filename,
            content_type=content_type,
            size_bytes=len(content),
            storage_key=storage_key,
        )
        db.add(record)
        if purpose == "PROFILE_IMAGE":
            if user.role == "provider":
                profile.avatar_url = f"/api/v1/public/uploads/{upload_id}"
            else:
                profile.avatar_url = f"/api/v1/uploads/{upload_id}"
        db.commit()
        db.refresh(record)
        return record
    except Exception:
        destination.unlink(missing_ok=True)
        db.rollback()
        raise


def get_upload_for_user(db: Session, user: User, upload_id: uuid.UUID) -> Upload:
    upload = db.get(Upload, upload_id)
    if not upload:
        raise _error(404, "UPLOAD_NOT_FOUND", "The file was not found.")
    allowed = upload.owner_id == user.id or user.role == "admin"
    if upload.job_id:
        job = db.get(Job, upload.job_id)
        allowed = allowed or bool(
            job and user.id in {job.customer_id, job.accepted_provider_id}
        )
    if not allowed:
        raise _error(403, "UPLOAD_FORBIDDEN", "You cannot access this file.")
    return upload


def get_public_provider_avatar(db: Session, upload_id: uuid.UUID) -> Upload:
    upload = db.get(Upload, upload_id)
    if not upload or upload.purpose != "PROFILE_IMAGE":
        raise _error(404, "UPLOAD_NOT_FOUND", "The image was not found.")
    provider = db.get(User, upload.owner_id)
    profile = db.get(ProviderProfile, upload.owner_id)
    expected_url = f"/api/v1/public/uploads/{upload_id}"
    if (
        not provider
        or provider.role != "provider"
        or not provider.is_active
        or not profile
        or profile.avatar_url != expected_url
    ):
        raise _error(404, "UPLOAD_NOT_FOUND", "The image was not found.")
    return upload


def upload_path(upload: Upload) -> Path:
    path = (
        Path(get_settings().upload_storage_dir).expanduser().resolve()
        / upload.storage_key
    )
    if not path.is_file():
        raise _error(404, "UPLOAD_NOT_FOUND", "The file was not found.")
    return path


def list_uploads_for_user(
    db: Session,
    user: User,
    *,
    job_id: uuid.UUID | None = None,
    purpose: str | None = None,
) -> list[Upload]:
    statement = select(Upload).order_by(
        Upload.created_at.desc(), Upload.id.desc()
    )
    if job_id:
        job = db.get(Job, job_id)
        if not job:
            raise _error(404, "JOB_NOT_FOUND", "The job was not found.")
        if user.role != "admin" and user.id not in {
            job.customer_id,
            job.accepted_provider_id,
        }:
            raise _error(
                403,
                "UPLOAD_FORBIDDEN",
                "You cannot access files for this job.",
            )
        statement = statement.where(Upload.job_id == job_id)
    elif user.role != "admin":
        statement = statement.where(Upload.owner_id == user.id)
    if purpose:
        if purpose not in ALLOWED_PURPOSES:
            raise _error(
                422,
                "UPLOAD_PURPOSE_INVALID",
                "Choose a supported upload purpose.",
            )
        statement = statement.where(Upload.purpose == purpose)
    return list(db.scalars(statement.limit(100)))
