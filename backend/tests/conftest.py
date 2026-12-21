"""Shared test setup.

Tests use explicit settings instead of backend/.env, so they give the same result
on every machine.
"""

import os

# Before the app is imported: tests never touch backend/.env's database or dev.db.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["AUTH_MODE"] = "dev"
os.environ["ENVIRONMENT"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "test",
        "cors_origins": ["http://localhost:3000"],
        "database_url": "sqlite://",  # a fresh in-memory database per app
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def app():
    return create_app(make_settings())


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)
