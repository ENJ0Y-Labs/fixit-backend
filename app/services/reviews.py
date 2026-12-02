import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.customer import Job
from app.models.profile import ProviderProfile
from app.models.review import Review
from app.models.user import User


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message},
    )


def create_customer_review(
    db: Session,
    customer_id: uuid.UUID,
    job_id: uuid.UUID,
    payload: dict,
) -> dict:
    job = db.scalar(
        select(Job)
        .where(Job.id == job_id, Job.customer_id == customer_id)
        .with_for_update()
    )
    if not job:
        raise _error(404, "JOB_NOT_FOUND", "Completed job was not found.")
    if job.status != "COMPLETED" or not job.accepted_provider_id:
        raise _error(
            409,
            "REVIEW_NOT_AVAILABLE",
            "Reviews are available after a job is completed.",
        )
    existing = db.scalar(select(Review).where(Review.job_id == job_id))
    if existing:
        raise _error(
            409,
            "REVIEW_ALREADY_SUBMITTED",
            "A review has already been submitted for this job.",
        )

    review = Review(
        job_id=job.id,
        customer_id=customer_id,
        provider_id=job.accepted_provider_id,
        rating=payload["rating"],
        comment=payload.get("comment"),
        is_anonymous=payload.get("anonymous", False),
    )
    db.add(review)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _error(
            409,
            "REVIEW_ALREADY_SUBMITTED",
            "A review has already been submitted for this job.",
        ) from exc
    db.refresh(review)
    return serialize_review(review, job=job)


def serialize_review(
    review: Review,
    *,
    job: Job | None = None,
    customer: User | None = None,
) -> dict:
    job = job or review.job
    customer = customer or review.customer
    customer_profile = customer.customer_profile if customer else None
    return {
        "id": str(review.id),
        "jobId": str(review.job_id),
        "jobTitle": job.title if job else None,
        "jobReference": str(review.job_id)[:8].upper(),
        "rating": review.rating,
        "comment": review.comment,
        "anonymous": review.is_anonymous,
        "customerName": (
            "Anonymous customer"
            if review.is_anonymous
            else (
                customer_profile.display_name
                if customer_profile
                else "Customer"
            )
        ),
        "createdAt": review.created_at.isoformat(),
    }


def list_provider_reviews(
    db: Session,
    provider_id: uuid.UUID,
    *,
    limit: int = 50,
) -> dict:
    reviews = list(
        db.scalars(
            select(Review)
            .options(
                joinedload(Review.job),
                joinedload(Review.customer).joinedload(User.customer_profile),
            )
            .where(Review.provider_id == provider_id)
            .order_by(Review.created_at.desc(), Review.id.desc())
            .limit(limit)
        ).unique()
    )
    average = db.scalar(
        select(func.avg(Review.rating)).where(Review.provider_id == provider_id)
    )
    count = (
        db.scalar(
            select(func.count(Review.id)).where(Review.provider_id == provider_id)
        )
        or 0
    )
    return {
        "items": [serialize_review(item) for item in reviews],
        "summary": {
            "averageRating": (
                float(Decimal(str(average)).quantize(Decimal("0.1")))
                if average is not None
                else None
            ),
            "count": count,
        },
    }


def list_public_provider_reviews(
    db: Session,
    provider_id: uuid.UUID,
    *,
    limit: int = 20,
) -> dict | None:
    provider = db.scalar(
        select(User)
        .join(ProviderProfile, ProviderProfile.user_id == User.id)
        .where(
            User.id == provider_id,
            User.role == "provider",
            User.is_active.is_(True),
        )
    )
    if not provider:
        return None
    return list_provider_reviews(db, provider_id, limit=limit)
