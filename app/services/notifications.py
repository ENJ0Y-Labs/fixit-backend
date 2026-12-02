import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.notification import Notification
from app.models.user import User
from app.services.email import send_auth_email

logger = logging.getLogger(__name__)


def create_notification(
    db: Session,
    recipient: User,
    *,
    event_type: str,
    title: str,
    body: str,
    resource_url: str | None = None,
    email: bool = True,
) -> Notification | None:
    settings = get_settings()
    status = "NOT_REQUESTED"
    if email:
        if settings.mailgun_api_key and settings.mailgun_domain:
            status = "PENDING"
        elif settings.app_env.lower() in {"development", "test"}:
            status = "SUPPRESSED"
        else:
            status = "FAILED"

    notification = Notification(
        recipient_id=recipient.id,
        event_type=event_type,
        title=title,
        body=body,
        resource_url=resource_url,
        email_status=status,
    )
    db.add(notification)
    try:
        db.commit()
        db.refresh(notification)
    except SQLAlchemyError:
        db.rollback()
        logger.exception(
            "Could not persist notification for recipient %s", recipient.id
        )
        return None

    if status == "PENDING":
        try:
            send_auth_email(to=recipient.email, subject=title, text=body)
            notification.email_status = "SENT"
        except Exception:
            logger.exception(
                "Notification email delivery failed for notification %s",
                notification.id,
            )
            notification.email_status = "FAILED"
        try:
            db.commit()
            db.refresh(notification)
        except SQLAlchemyError:
            db.rollback()
            logger.exception(
                "Could not persist email status for notification %s",
                notification.id,
            )
    elif status == "FAILED":
        logger.error(
            "Mailgun is not configured; notification email %s was not sent",
            notification.id,
        )
    return notification


def list_notifications(
    db: Session, recipient_id: uuid.UUID, *, limit: int = 30
) -> dict:
    items = list(
        db.scalars(
            select(Notification)
            .where(Notification.recipient_id == recipient_id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        )
    )
    unread_count = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_id == recipient_id,
                Notification.read_at.is_(None),
            )
        )
        or 0
    )
    return {
        "items": [serialize_notification(item) for item in items],
        "unreadCount": unread_count,
    }


def mark_notification_read(
    db: Session, recipient_id: uuid.UUID, notification_id: uuid.UUID, read: bool
) -> dict:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_id == recipient_id,
        )
    )
    if not notification:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NOTIFICATION_NOT_FOUND",
                "message": "Notification was not found.",
            },
        )
    notification.read_at = datetime.now(UTC) if read else None
    db.commit()
    db.refresh(notification)
    return serialize_notification(notification)


def serialize_notification(notification: Notification) -> dict:
    return {
        "id": str(notification.id),
        "type": notification.event_type,
        "title": notification.title,
        "body": notification.body,
        "url": notification.resource_url,
        "read": notification.read_at is not None,
        "createdAt": notification.created_at.isoformat(),
        "emailStatus": notification.email_status,
    }
