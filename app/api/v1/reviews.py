import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.auth import _require_csrf, require_role
from app.db.session import get_db_session
from app.models.customer import Job
from app.models.user import User
from app.schemas.review import ReviewCreate
from app.services.notifications import create_notification
from app.services.reviews import (
    create_customer_review,
    list_provider_reviews,
)

customer_router = APIRouter(prefix="/customer/me", tags=["Customer reviews"])
provider_router = APIRouter(prefix="/provider/me", tags=["Provider reviews"])

CustomerUser = Annotated[User, Depends(require_role("customer"))]
ProviderUser = Annotated[User, Depends(require_role("provider"))]


@customer_router.post("/jobs/{job_id}/review", status_code=201)
def post_job_review(
    job_id: uuid.UUID,
    payload: ReviewCreate,
    request: Request,
    user: CustomerUser,
    db: Session = Depends(get_db_session),
):
    _require_csrf(request, db, user)
    result = create_customer_review(db, user.id, job_id, payload.model_dump())
    job = db.get(Job, job_id)
    provider = (
        db.get(User, job.accepted_provider_id)
        if job and job.accepted_provider_id
        else None
    )
    if provider and provider.is_active and job:
        create_notification(
            db,
            provider,
            event_type="NEW_REVIEW",
            title="You received a customer review",
            body=f"A customer reviewed your work on “{job.title}”.",
            resource_url="/reviews",
        )
    return {"data": result}


@provider_router.get("/reviews")
def get_provider_reviews(
    user: ProviderUser,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db_session),
):
    return {"data": list_provider_reviews(db, user.id, limit=limit)}
