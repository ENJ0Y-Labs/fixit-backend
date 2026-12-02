import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import current_user
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.admin import (
    AdminAuditEvent,
    AdminSetting,
    ProviderVerification,
    SupportCase,
    SupportCaseMessage,
)
from app.models.customer import Bid, Job
from app.models.profile import AdminProfile, CustomerProfile, ProviderProfile
from app.models.service_category import ServiceCategory
from app.models.user import User


@pytest.fixture
def admin_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    admin = User(
        email="admin@example.test", password_hash="unused", role="admin", is_active=True
    )
    customer = User(
        email="customer@example.test",
        phone="08011111111",
        password_hash="unused",
        role="customer",
        is_active=True,
    )
    provider = User(
        email="provider@example.test",
        phone="08022222222",
        password_hash="unused",
        role="provider",
        is_active=True,
    )
    with factory() as db:
        db.add_all([admin, customer, provider])
        db.flush()
        db.add_all(
            [
                AdminProfile(user_id=admin.id, display_name="Admin One"),
                CustomerProfile(
                    user_id=customer.id,
                    display_name="Customer One",
                    default_city="Port Harcourt",
                    default_state="Rivers",
                ),
                ProviderProfile(
                    user_id=provider.id,
                    display_name="Provider One",
                    headline="Plumbing",
                    service_area_city="Port Harcourt",
                    service_area_state="Rivers",
                ),
            ]
        )
        category = ServiceCategory(slug="plumbing", name="Plumbing", is_active=True)
        db.add(category)
        db.commit()
        ids = {
            "admin": admin.id,
            "customer": customer.id,
            "provider": provider.id,
            "category": category.id,
        }

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_session
    app.dependency_overrides[current_user] = lambda: admin
    with TestClient(app) as client:
        yield client, ids, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_admin_role_is_required(admin_client):
    (
        client,
        ids,
        _,
    ) = admin_client
    customer = User(
        id=ids["customer"],
        email="customer@example.test",
        password_hash="unused",
        role="customer",
        is_active=True,
    )
    app.dependency_overrides[current_user] = lambda: customer
    response = client.get("/api/v1/admin/dashboard")
    assert response.status_code == 403


def test_customer_and_provider_management_is_persisted_and_audited(admin_client):
    client, ids, factory = admin_client
    listing = client.get("/api/v1/admin/customers", params={"search": "Customer"})
    assert listing.status_code == 200
    assert listing.json()["data"]["items"][0]["email"] == "customer@example.test"

    changed = client.patch(
        f"/api/v1/admin/customers/{ids['customer']}",
        json={"isActive": False, "reason": "Repeated policy violations"},
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["isActive"] is False

    with factory() as db:
        assert db.get(User, ids["customer"]).is_active is False
        event = db.scalar(
            select(AdminAuditEvent).where(
                AdminAuditEvent.resource_id == str(ids["customer"])
            )
        )
        assert event.action == "CUSTOMER_ACCOUNT_STATUS_CHANGED"
        assert event.reason == "Repeated policy violations"

    self_change = client.patch(
        f"/api/v1/providers/{ids['provider']}",
        json={"isActive": False, "reason": "Not applicable"},
    )
    assert self_change.status_code == 404


def test_admin_customer_endpoint_does_not_expose_admin_accounts(admin_client):
    client, ids, _ = admin_client
    response = client.patch(
        f"/api/v1/admin/customers/{ids['admin']}",
        json={"isActive": False, "reason": "Test"},
    )
    assert response.status_code == 404


def test_verification_decisions_are_persisted_with_reviewer_and_reason(admin_client):
    client, ids, factory = admin_client
    queue = client.get("/api/v1/admin/verifications")
    assert queue.status_code == 200
    assert queue.json()["data"]["items"][0]["status"] == "PENDING_REVIEW"

    decision = client.post(
        f"/api/v1/admin/verifications/{ids['provider']}/decision",
        json={"decision": "APPROVED", "reason": "Identity reviewed by operations"},
    )
    assert decision.status_code == 200
    assert decision.json()["data"]["status"] == "APPROVED"
    with factory() as db:
        record = db.get(ProviderVerification, ids["provider"])
        assert record.reviewed_by == ids["admin"]
        assert record.decision_reason == "Identity reviewed by operations"


def test_admin_can_cancel_only_unassigned_jobs_and_declines_pending_bids(admin_client):
    client, ids, factory = admin_client
    with factory() as db:
        job = Job(
            customer_id=ids["customer"],
            category_id=ids["category"],
            title="Repair a leaking tap",
            description="Tap is leaking under the sink.",
            urgency="NORMAL",
            service_location="Rumuola, Port Harcourt",
            budget_kobo=2500000,
            status="AWAITING_BIDS",
        )
        db.add(job)
        db.flush()
        bid = Bid(
            job_id=job.id,
            provider_id=ids["provider"],
            amount_kobo=2000000,
            message="I can repair this.",
            status="PENDING",
        )
        db.add(bid)
        db.commit()
        job_id, bid_id = job.id, bid.id

    cancelled = client.patch(
        f"/api/v1/admin/jobs/{job_id}",
        json={"status": "CANCELLED", "reason": "Customer safety report"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == "CANCELLED"
    with factory() as db:
        assert db.get(Bid, bid_id).status == "DECLINED"


def test_categories_are_created_updated_and_soft_deleted(admin_client):
    client, _, factory = admin_client
    created = client.post(
        "/api/v1/admin/categories",
        json={
            "name": "Electrical",
            "slug": "electrical",
            "description": "Electrical repairs",
        },
    )
    assert created.status_code == 201
    category_id = created.json()["data"]["id"]
    updated = client.patch(
        f"/api/v1/admin/categories/{category_id}",
        json={"description": "Home electrical work", "sortOrder": 5},
    )
    assert updated.status_code == 200
    deleted = client.delete(f"/api/v1/admin/categories/{category_id}")
    assert deleted.status_code == 200
    with factory() as db:
        category = db.get(ServiceCategory, uuid.UUID(category_id))
        assert category.is_active is False


def test_settings_support_replies_and_audit_events_persist(admin_client):
    client, ids, factory = admin_client
    settings = client.patch(
        "/api/v1/admin/settings",
        json={
            "settings": {"supportEmail": "support@example.test", "defaultRegion": "NG"}
        },
    )
    assert settings.status_code == 200
    assert (
        client.get("/api/v1/admin/settings").json()["data"]["settings"]["defaultRegion"]
        == "NG"
    )

    with factory() as db:
        case = SupportCase(
            case_type="SUPPORT",
            subject="Unable to update profile",
            summary="Customer cannot save profile changes.",
            category="Account access",
            status="OPEN",
            priority="NORMAL",
            customer_id=ids["customer"],
        )
        db.add(case)
        db.commit()
        case_id = case.id

    reply = client.post(
        f"/api/v1/admin/support-cases/{case_id}/messages",
        json={"message": "We are reviewing the profile update issue."},
    )
    assert reply.status_code == 201
    assert reply.json()["data"]["sender"] == "Admin"
    with factory() as db:
        message = db.scalar(
            select(SupportCaseMessage).where(SupportCaseMessage.case_id == case_id)
        )
        assert message.body == "We are reviewing the profile update issue."
        assert (
            db.scalar(select(AdminSetting).where(AdminSetting.key == "platform")).value[
                "defaultRegion"
            ]
            == "NG"
        )
        actions = {item.action for item in db.scalars(select(AdminAuditEvent))}
        assert "PLATFORM_SETTINGS_UPDATED" in actions
        assert "SUPPORT_REPLY_ADDED" in actions


def test_dashboard_analytics_and_audit_feed_use_database_records(admin_client):
    client, ids, factory = admin_client
    with factory() as db:
        db.add(
            Job(
                customer_id=ids["customer"],
                category_id=ids["category"],
                title="Paint bedroom",
                description="Paint one bedroom.",
                urgency="NORMAL",
                service_location="GRA, Port Harcourt",
                budget_kobo=15000000,
                status="AWAITING_BIDS",
            )
        )
        db.commit()
    dashboard = client.get("/api/v1/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["data"]["customers"] == 1
    assert dashboard.json()["data"]["providers"] == 1
    assert dashboard.json()["data"]["jobs"] == 1
    report = client.get("/api/v1/admin/analytics", params={"days": 7})
    assert report.status_code == 200
    assert report.json()["data"]["estimatedRequestedBudgetKobo"] == 15000000
    assert (
        report.json()["data"]["budgetMetric"] == "customer_requested_budget_not_revenue"
    )
    assert client.get("/api/v1/admin/audit-events").status_code == 200
