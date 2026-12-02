import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.auth import _require_csrf, require_role
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.admin import (
    AdminCaseUpdate,
    AdminCustomerUpdate,
    AdminJobUpdate,
    AdminProviderUpdate,
    CategoryCreate,
    CategoryUpdate,
    SettingsUpdate,
    SupportReply,
    VerificationDecision,
)
from app.services import admin as service

router = APIRouter(prefix="/admin", tags=["Admin"])
AdminUser = Annotated[User, Depends(require_role("admin"))]


def _csrf(request: Request, db: Session, user: User) -> None:
    _require_csrf(request, db, user)


@router.get("/dashboard")
def admin_dashboard(user: AdminUser, db: Session = Depends(get_db_session)):
    return {"data": service.dashboard(db)}


@router.get("/customers")
def admin_customers(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_accounts(
            db,
            "customer",
            search=search,
            status=status,
            verification=None,
            limit=limit,
            cursor=cursor,
        )
    }


@router.get("/customers/{customer_id}")
def admin_customer(
    customer_id: uuid.UUID, user: AdminUser, db: Session = Depends(get_db_session)
):
    return {"data": service.get_account(db, "customer", customer_id)}


@router.patch("/customers/{customer_id}")
def patch_admin_customer(
    customer_id: uuid.UUID,
    payload: AdminCustomerUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.update_account(
            db,
            user,
            customer_id,
            "customer",
            payload.model_dump(exclude_unset=True),
            request,
        )
    }


@router.get("/providers")
def admin_providers(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    verification: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    data = service.list_accounts(
        db,
        "provider",
        search=search,
        status=status,
        verification=verification,
        limit=limit,
        cursor=cursor,
    )
    return {"data": data}


@router.get("/providers/{provider_id}")
def admin_provider(
    provider_id: uuid.UUID, user: AdminUser, db: Session = Depends(get_db_session)
):
    return {"data": service.get_account(db, "provider", provider_id)}


@router.patch("/providers/{provider_id}")
def patch_admin_provider(
    provider_id: uuid.UUID,
    payload: AdminProviderUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.update_account(
            db,
            user,
            provider_id,
            "provider",
            payload.model_dump(exclude_unset=True),
            request,
        )
    }


@router.get("/verifications")
def admin_verifications(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_verifications(
            db, search=search, status=status, limit=limit, cursor=cursor
        )
    }


@router.post("/verifications/{verification_id}/decision")
def post_verification_decision(
    verification_id: uuid.UUID,
    payload: VerificationDecision,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.decide_verification(
            db, user, verification_id, payload.decision, payload.reason, request
        )
    }


@router.get("/jobs")
def admin_jobs(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    category_id: uuid.UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_jobs(
            db,
            search=search,
            status=status,
            category_id=category_id,
            limit=limit,
            cursor=cursor,
        )
    }


@router.get("/jobs/{job_id}")
def admin_job(
    job_id: uuid.UUID, user: AdminUser, db: Session = Depends(get_db_session)
):
    return {"data": service.get_job(db, job_id)}


@router.patch("/jobs/{job_id}")
def patch_admin_job(
    job_id: uuid.UUID,
    payload: AdminJobUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    if payload.status != "CANCELLED":
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail={
                "code": "JOB_ACTION_INVALID",
                "message": "Only cancellation of jobs awaiting bids is supported.",
            },
        )
    return {"data": service.update_job(db, user, job_id, payload.reason, request)}


@router.get("/disputes")
def admin_disputes(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_cases(
            db,
            "DISPUTE",
            search=search,
            status=status,
            priority=priority,
            limit=limit,
            cursor=cursor,
        )
    }


@router.get("/disputes/{dispute_id}")
def admin_dispute(
    dispute_id: uuid.UUID, user: AdminUser, db: Session = Depends(get_db_session)
):
    return {"data": service.get_case(db, dispute_id, "DISPUTE")}


@router.patch("/disputes/{dispute_id}")
def patch_admin_dispute(
    dispute_id: uuid.UUID,
    payload: AdminCaseUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.update_case(
            db,
            user,
            dispute_id,
            "DISPUTE",
            payload.model_dump(exclude_unset=True),
            request,
        )
    }


@router.get("/support-cases")
def admin_support_cases(
    user: AdminUser,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_cases(
            db,
            "SUPPORT",
            search=search,
            status=status,
            priority=priority,
            limit=limit,
            cursor=cursor,
        )
    }


@router.post("/support-cases/{case_id}/messages", status_code=201)
def post_support_reply(
    case_id: uuid.UUID,
    payload: SupportReply,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": service.reply_case(db, user, case_id, payload.message, request)}


@router.get("/categories")
def admin_categories(
    user: AdminUser,
    search: str | None = None,
    active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_categories(
            db, search=search, active=active, limit=limit, cursor=cursor
        )
    }


@router.post("/categories", status_code=201)
def post_admin_category(
    payload: CategoryCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.create_category(
            db, user, payload.model_dump(by_alias=False), request
        )
    }


@router.patch("/categories/{category_id}")
def patch_admin_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {
        "data": service.update_category(
            db,
            user,
            category_id,
            payload.model_dump(exclude_unset=True, by_alias=False),
            request,
        )
    }


@router.delete("/categories/{category_id}")
def delete_admin_category(
    category_id: uuid.UUID,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": service.deactivate_category(db, user, category_id, request)}


@router.get("/analytics")
def admin_analytics(
    user: AdminUser,
    days: int = Query(default=30, ge=7, le=90),
    db: Session = Depends(get_db_session),
):
    if days not in (7, 30, 90):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail={
                "code": "ANALYTICS_PERIOD_INVALID",
                "message": "Choose a 7, 30, or 90 day reporting period.",
            },
        )
    return {"data": service.analytics(db, days)}


@router.get("/settings")
def admin_settings(user: AdminUser, db: Session = Depends(get_db_session)):
    return {"data": service.get_settings(db)}


@router.patch("/settings")
def patch_admin_settings(
    payload: SettingsUpdate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db_session),
):
    _csrf(request, db, user)
    return {"data": service.update_settings(db, user, payload.settings, request)}


@router.get("/audit-events")
def admin_audit_events(
    user: AdminUser,
    resource_type: str | None = None,
    action: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db_session),
):
    return {
        "data": service.list_audit_events(
            db, resource_type=resource_type, action=action, limit=limit, cursor=cursor
        )
    }
