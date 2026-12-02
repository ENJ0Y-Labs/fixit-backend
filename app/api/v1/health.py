from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import get_engine

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Check API liveness")
def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "application": get_settings().app_name,
    }


@router.get("/health/ready", summary="Check API and database readiness")
def readiness_check() -> dict[str, str]:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "DATABASE_UNAVAILABLE",
                "message": "The service is temporarily unavailable.",
            },
        ) from error

    return {
        "status": "ready",
        "application": get_settings().app_name,
        "database": "connected",
    }
