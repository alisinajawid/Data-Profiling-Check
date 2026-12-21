"""Phase 2.5: settings are read correctly from environment variables."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch) -> None:
    """conftest.py sets test values; these tests check the real defaults."""
    for name in ("ENVIRONMENT", "DATABASE_URL", "AUTH_MODE"):
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.cors_origins == ["http://localhost:3000"]
    assert settings.max_upload_bytes == 10 * 1024 * 1024
    assert settings.database_url is None


def test_comma_separated_origins_and_trailing_slash(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://my-app.vercel.app/")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://localhost:3000", "https://my-app.vercel.app"]


def test_json_list_origins_still_work(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:3000"]')
    assert Settings(_env_file=None).cors_origins == ["http://localhost:3000"]


def test_database_url_is_hidden_when_printed(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:hunter2@host/db")
    settings = Settings(_env_file=None)
    assert "hunter2" not in repr(settings)
    assert settings.database_url.get_secret_value().endswith("@host/db")


@pytest.mark.parametrize("name, value", [("MAX_UPLOAD_MB", "0"), ("LOG_LEVEL", "LOUD")])
def test_invalid_values_fail_at_startup(monkeypatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
