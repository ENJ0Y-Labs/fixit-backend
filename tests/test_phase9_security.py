from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import HTTPException\nfrom fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.api.v1 import auth as auth_api
from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db_session
from app.models.profile import CustomerProfile
from app.models.user import User
from app.services.payments import UnconfiguredPaymentGateway
from fastapi import HTTPException


@pytest.fixture
def security_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, object]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(
        app_env="test",
        cookie_secure=False,
        allowed_origins="http://localhost:5173",
    )
    monkeypatch.setattr(auth_api, "get_settings", lambda: settings)

    with factory() as db:
        customer = User(
            email="phase9-customer@example.test",
            password_hash=hash_password("correct horse battery staple"),
            role="customer",
            is_active=True,
        )
        db.add(customer)
        db.flush()
        db.add(CustomerProfile(user_id=customer.id, display_name="Phase Nine"))
        db.commit()
        customer_id = customer.id

    def override_session():
        with factory() as session:
            yield session

    main.app.dependency_overrides[get_db_session] = override_session
    with TestClient(main.app) as client:
        yield client, customer_id
    main.app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def _login(client: TestClient) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "phase9-customer@example.test",
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 200
    csrf = client.cookies.get("fixit_csrf")
    assert csrf
    return csrf


def test_protected_customer_api_rejects_anonymous_requests(security_client) -> None:
    client, _ = security_client
    response = client.get("/api/v1/customer/me")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"


def test_customer_session_cannot_access_admin_api(security_client) -> None:
    client, _ = security_client
    _login(client)
    response = client.get("/api/v1/admin/dashboard")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"


def test_cookie_authenticated_mutation_requires_csrf_token(security_client) -> None:
    client, _ = security_client
    _login(client)
    response = client.patch(
        "/api/v1/customer/me",
        headers={"Origin": "http://localhost:5173"},
        json={"displayName": "Changed"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "CSRF_INVALID"


def test_cookie_authenticated_mutation_rejects_untrusted_origin(
    security_client,
) -> None:
    client, _ = security_client
    _login(client)
    response = client.patch(
        "/api/v1/customer/me",
        headers={
            "Origin": "https://attacker.example",
            "X-CSRF-Token": client.cookies.get("fixit_csrf", ""),
        },
        json={"displayName": "Changed"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ORIGIN_INVALID"


def test_logout_revokes_the_server_session(security_client) -> None:
    client, _ = security_client
    csrf = _login(client)
    response = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert response.json()["data"]["loggedOut"] is True
    assert client.get("/api/v1/auth/me").status_code == 401


def test_user_role_constraint_rejects_unknown_roles(security_client) -> None:
    _, customer_id = security_client
    # The test database uses the same SQLAlchemy metadata constraints as production.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(
            User(
                email="invalid-role@example.test",
                password_hash="not-a-real-hash",
                role="superuser",
                is_active=True,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
    engine.dispose()
    assert customer_id is not None


def test_unconfigured_payment_gateway_fails_closed() -> None:
    gateway = UnconfiguredPaymentGateway()
    with pytest.raises(HTTPException) as error:
        gateway.initialize_payment(
            reference="job-reference",
            amount_kobo=2500000,
            email="customer@example.test",
        )
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "PAYMENT_PROVIDER_UNCONFIGURED"
    assert gateway.verify_webhook(payload=b"{}", signature="forged") is False


def test_health_endpoint_survives_repeated_smoke_requests(security_client) -> None:
    client, _ = security_client
    responses = [client.get("/api/v1/health") for _ in range(30)]
    assert all(response.status_code == 200 for response in responses)
