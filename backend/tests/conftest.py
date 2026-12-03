"""Shared test setup.

Tests use explicit settings instead of backend/.env, so they give the same result
on every machine.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"environment": "test", "cors_origins": ["http://localhost:3000"]}
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def app():
    return create_app(make_settings())


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)
