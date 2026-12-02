import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.auth import _require_csrf, require_role
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.notification import NotificationReadUpdate
from app.services.notifications import list_notifications, mark_notification_read

customer_router = APIRouter(
    prefix="/customer/me/notifications", tags=["Customer notifications"]
)
provider_router = APIRouter(
    prefix="/provider/me/notifications", tags=["Provider notifications"]
)
admin_router = APIRouter(
    prefix="/admin/me/notifications", tags=["Admin notifications"]
)
CustomerUser = Annotated[User, Depends(require_role("customer"))]
ProviderUser = Annotated[User, Depends(require_role("provider"))]
AdminUser = Annotated[User, Depends(require_role("admin"))]


def _csrf(request: Request, db: Session, user: User) -> None:
    _require_csrf(request, db, user)


@customer_router.get("")
def customer_notifications(
    user: CustomerUser,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db_session),
):
    return {"data": list_notifications(db, user.id, limit=limit)}


@customer_router.patch("/{notification_id}")
def patch_customer_notification(
    notification_id: uuid.UUID,
    payload: NotificationReadUpdate,
    request: Request,
    user: CustomerUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": mark_notification_read(db, user.id, notification_id, payload.read)}


@provider_router.get("")
def provider_notifications(
    user: ProviderUser,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db_session),
):
    return {"data": list_notifications(db, user.id, limit=limit)}


@provider_router.patch("/{notification_id}")
def patch_provider_notification(
    notification_id: uuid.UUID,
    payload: NotificationReadUpdate,
    request: Request,
    user: ProviderUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": mark_notification_read(db, user.id, notification_id, payload.read)}


@admin_router.get("")
def admin_notifications(
    user: AdminUser,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db_session),
):
    return {"data": list_notifications(db, user.id, limit=limit)}


@admin_router.patch("/{notification_id}")
def patch_admin_notification(
    notification_id: uuid.UUID,
    payload: NotificationReadUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": mark_notification_read(db, user.id, notification_id, payload.read)}
