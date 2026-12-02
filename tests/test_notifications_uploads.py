from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import current_user
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.notification import Notification
from app.models.profile import CustomerProfile, ProviderProfile
from app.models.user import User
from app.services import uploads as upload_service


@pytest.fixture
def notification_upload_clients(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    customer = User(
        email="phase8-customer@example.test",
        password_hash="unused",
        role="customer",
        is_active=True,
    )
    provider = User(
        email="phase8-provider@example.test",
        password_hash="unused",
        role="provider",
        is_active=True,
    )
    other = User(
        email="phase8-other@example.test",
        password_hash="unused",
        role="customer",
        is_active=True,
    )
    with factory() as db:
        db.add_all([customer, provider, other])
        db.flush()
        db.add_all(
            [
                CustomerProfile(user_id=customer.id, display_name="Customer One"),
                ProviderProfile(user_id=provider.id, display_name="Provider One"),
                CustomerProfile(user_id=other.id, display_name="Customer Two"),
            ]
        )
        notification = Notification(
            recipient_id=customer.id,
            event_type="NEW_BID",
            title="New bid",
            body="A provider sent a bid.",
            email_status="SUPPRESSED",
        )
        db.add(notification)
        db.commit()
        notification_id = notification.id

    settings = SimpleNamespace(
        upload_max_bytes=2048,
        upload_storage_dir=str(tmp_path),
        app_env="test",
        mailgun_api_key=None,
        mailgun_domain=None,
    )
    monkeypatch.setattr(upload_service, "get_settings", lambda: settings)
    monkeypatch.setattr("app.api.v1.uploads.get_settings", lambda: settings)

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_session
    yield customer, provider, other, notification_id, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@contextmanager
def as_client(user):
    app.dependency_overrides[current_user] = lambda: user
    with TestClient(app) as client:
        yield client


def test_notification_feed_and_read_state_are_recipient_scoped(
    notification_upload_clients,
):
    customer, _, other, notification_id, _ = notification_upload_clients
    with as_client(customer) as client:
        feed = client.get("/api/v1/customer/me/notifications")
        assert feed.status_code == 200
        assert feed.json()["data"]["unreadCount"] == 1
        updated = client.patch(
            f"/api/v1/customer/me/notifications/{notification_id}",
            json={"read": True},
        )
        assert updated.status_code == 200
        assert updated.json()["data"]["read"] is True

    with as_client(other) as client:
        forbidden = client.patch(
            f"/api/v1/customer/me/notifications/{notification_id}",
            json={"read": True},
        )
        assert forbidden.status_code == 404


def test_provider_document_is_private_and_owner_scoped(notification_upload_clients):
    _, provider, customer, _, _ = notification_upload_clients
    with as_client(provider) as client:
        response = client.post(
            "/api/v1/uploads",
            data={"purpose": "PROVIDER_DOCUMENT"},
            files={
                "file": (
                    "identity.pdf",
                    b"%PDF-1.7\nprivate evidence",
                    "application/pdf",
                )
            },
        )
        assert response.status_code == 201
        upload_id = response.json()["data"]["id"]
        downloaded = client.get(f"/api/v1/uploads/{upload_id}")
        assert downloaded.status_code == 200
        assert downloaded.content.startswith(b"%PDF-")

    with as_client(customer) as client:
        denied = client.get(f"/api/v1/uploads/{upload_id}")
        assert denied.status_code == 403


def test_upload_rejects_content_type_spoofing(notification_upload_clients):
    _, provider, _, _, _ = notification_upload_clients
    with as_client(provider) as client:
        response = client.post(
            "/api/v1/uploads",
            data={"purpose": "PROVIDER_DOCUMENT"},
            files={"file": ("fake.pdf", b"not a PDF", "application/pdf")},
        )
        assert response.status_code == 415
        assert response.json()["detail"]["code"] == "UPLOAD_CONTENT_INVALID"


def test_provider_profile_image_is_public_only_while_selected(
    notification_upload_clients,
):
    _, provider, _, _, factory = notification_upload_clients
    with as_client(provider) as client:
        response = client.post(
            "/api/v1/uploads",
            data={"purpose": "PROFILE_IMAGE"},
            files={
                "file": (
                    "avatar.png",
                    b"\x89PNG\r\n\x1a\nimage-data",
                    "image/png",
                )
            },
        )
        assert response.status_code == 201
        upload_id = response.json()["data"]["id"]
        public_image = client.get(f"/api/v1/public/uploads/{upload_id}")
        assert public_image.status_code == 200
        assert public_image.headers["content-type"] == "image/png"

    with factory() as db:
        profile = db.get(ProviderProfile, provider.id)
        profile.avatar_url = None
        db.commit()
    with as_client(provider) as client:
        no_longer_selected = client.get(f"/api/v1/public/uploads/{upload_id}")
        assert no_longer_selected.status_code == 404
