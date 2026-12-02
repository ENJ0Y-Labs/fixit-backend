from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.admin_uploads import router as admin_uploads_router
from app.api.v1.auth import router as auth_router
from app.api.v1.customer import router as customer_router
from app.api.v1.health import router as health_router
from app.api.v1.marketplace import router as marketplace_router
from app.api.v1.notifications import admin_router as admin_notifications_router
from app.api.v1.notifications import customer_router as customer_notifications_router
from app.api.v1.notifications import provider_router as provider_notifications_router
from app.api.v1.provider import router as provider_router
from app.api.v1.reviews import customer_router as customer_reviews_router
from app.api.v1.reviews import provider_router as provider_reviews_router
from app.api.v1.uploads import router as uploads_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(marketplace_router)
api_router.include_router(customer_router)
api_router.include_router(provider_router)
api_router.include_router(customer_reviews_router)
api_router.include_router(provider_reviews_router)
api_router.include_router(customer_notifications_router)
api_router.include_router(provider_notifications_router)
api_router.include_router(admin_notifications_router)
api_router.include_router(uploads_router)
api_router.include_router(admin_router)
api_router.include_router(admin_uploads_router)
