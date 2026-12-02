import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_cross_site_cookie_requires_secure_flag() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(cookie_samesite="none", cookie_secure=False)


def test_production_rejects_debug_mode() -> None:
    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(
            app_env="production",
            debug=True,
            cookie_secure=True,
            public_api_url="https://api.example.com",
            allowed_origins="https://app.example.com",
        )


def test_production_requires_https_and_explicit_origins() -> None:
    with pytest.raises(ValidationError, match="ALLOWED_ORIGINS"):
        Settings(
            app_env="production",
            cookie_secure=True,
            public_api_url="https://api.example.com",
            allowed_origins="*",
        )


def test_production_accepts_secure_https_configuration() -> None:
    settings = Settings(
        app_env="production",
        cookie_secure=True,
        cookie_samesite="lax",
        public_api_url="https://api.example.com",
        allowed_origins="https://app.example.com,https://provider.example.com",
    )

    assert settings.cors_origins == [
        "https://app.example.com",
        "https://provider.example.com",
    ]
