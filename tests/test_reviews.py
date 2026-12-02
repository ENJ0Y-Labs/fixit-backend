from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import current_user
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.customer import Job
from app.models.profile import CustomerProfile, ProviderProfile
from app.models.review import Review
from app.models.service_category import ServiceCategory
from app.models.user import User


@pytest.fixture
def review_clients():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    customer = User(
        email="review-customer@example.test",
        password_hash="unused",
        role="customer",
        is_active=True,
    )
    provider = User(
        email="review-provider@example.test",
        password_hash="unused",
        role="provider",
        is_active=True,
    )
    with factory() as db:
        db.add_all([customer, provider])
        db.flush()
        db.add_all(
            [
                CustomerProfile(user_id=customer.id, display_name="Customer One"),
                ProviderProfile(user_id=provider.id, display_name="Provider One"),
            ]
        )
        category = ServiceCategory(
            slug="review-plumbing", name="Plumbing", is_active=True
        )
        db.add(category)
        db.flush()
        completed = Job(
            customer_id=customer.id,
            category_id=category.id,
            title="Repair leaking tap",
            description="Repair the leaking kitchen tap.",
            urgency="NORMAL",
            service_location="Rumuola, Port Harcourt",
            status="COMPLETED",
            accepted_provider_id=provider.id,
            agreed_price_kobo=2500000,
        )
        in_progress = Job(
            customer_id=customer.id,
            category_id=category.id,
            title="Repair bathroom pipe",
            description="Repair the bathroom pipe.",
            urgency="NORMAL",
            service_location="Rumuola, Port Harcourt",
            status="IN_PROGRESS",
            accepted_provider_id=provider.id,
            agreed_price_kobo=1800000,
        )
        db.add_all([completed, in_progress])
        db.commit()
        ids = {
            "completed_job": completed.id,
            "in_progress_job": in_progress.id,
        }

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_session
    yield customer, provider, ids, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@contextmanager
def as_client(user):
    app.dependency_overrides[current_user] = lambda: user
    with TestClient(app) as client:
        yield client


def test_customer_can_review_only_their_completed_job(review_clients):
    customer_user, provider_user, ids, _ = review_clients
    with as_client(customer_user) as customer:
        response = customer.post(
            f"/api/v1/customer/me/jobs/{ids['completed_job']}/review",
            json={"rating": 5, "comment": "Excellent work.", "anonymous": False},
        )
        assert response.status_code == 201
        data = response.json()["data"]
        assert data["rating"] == 5
        assert data["customerName"] == "Customer One"

        duplicate = customer.post(
            f"/api/v1/customer/me/jobs/{ids['completed_job']}/review",
            json={"rating": 4},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "REVIEW_ALREADY_SUBMITTED"

    with as_client(provider_user) as provider:
        summary = provider.get("/api/v1/provider/me/reviews").json()["data"]
        assert summary["summary"] == {"averageRating": 5.0, "count": 1}
        assert summary["items"][0]["jobId"] == str(ids["completed_job"])


def test_anonymous_review_hides_customer_display_name(review_clients):
    customer_user, provider_user, ids, _ = review_clients
    with as_client(customer_user) as customer:
        response = customer.post(
            f"/api/v1/customer/me/jobs/{ids['completed_job']}/review",
            json={"rating": 4, "anonymous": True},
        )
        assert response.status_code == 201

    with as_client(provider_user) as provider:
        public = provider.get("/api/v1/provider/me/reviews").json()["data"]["items"][0]
        assert public["customerName"] == "Anonymous customer"
        assert public["anonymous"] is True


@pytest.mark.parametrize("rating", [0, 6, -1])
def test_review_rating_must_be_between_one_and_five(review_clients, rating):
    customer_user, _, ids, _ = review_clients
    with as_client(customer_user) as customer:
        response = customer.post(
            f"/api/v1/customer/me/jobs/{ids['completed_job']}/review",
            json={"rating": rating},
        )
        assert response.status_code == 422


def test_review_rejected_before_job_completion(review_clients):
    customer_user, _, ids, _ = review_clients
    with as_client(customer_user) as customer:
        response = customer.post(
            f"/api/v1/customer/me/jobs/{ids['in_progress_job']}/review",
            json={"rating": 5},
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "REVIEW_NOT_AVAILABLE"


def test_payment_intent_fails_closed_without_creating_transaction(review_clients):
    customer_user, _, ids, factory = review_clients
    with as_client(customer_user) as customer:
        response = customer.post(
            f"/api/v1/customer/me/jobs/{ids['completed_job']}/payment-intents",
            json={},
        )
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "PAYMENT_PROVIDER_UNCONFIGURED"

    with factory() as db:
        assert (
            db.scalar(select(Review).where(Review.job_id == ids["completed_job"]))
            is None
        )
