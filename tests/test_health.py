from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_healthy_status() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "FixIt API",
    }


def test_readiness_endpoint_checks_database_connection(monkeypatch) -> None:
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            return 1

    class Engine:
        def connect(self):
            return Connection()

    monkeypatch.setattr("app.api.v1.health.get_engine", Engine)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "application": "FixIt API",
        "database": "connected",
    }


def test_readiness_endpoint_returns_service_unavailable_when_database_fails(
    monkeypatch,
) -> None:
    class Engine:
        def connect(self):
            raise SQLAlchemyError("database unavailable")

    monkeypatch.setattr("app.api.v1.health.get_engine", Engine)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "DATABASE_UNAVAILABLE"


def test_root_endpoint_returns_api_information() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["application"] == "FixIt API"
    assert response.json()["health"] == "/api/v1/health"
