"""Phase 2.5: every error has the shape {"error": {code, message, details, request_id}}."""

import logging

import pytest
from fastapi import Query
from fastapi.testclient import TestClient

from app.core.errors import AppError, ErrorCode
from app.schemas import ErrorResponse


@pytest.fixture
def client(app) -> TestClient:
    # Extra routes that exist only in these tests, to trigger each kind of error.
    def raise_app_error() -> None:
        raise AppError(ErrorCode.FILE_TOO_LARGE, "Too big.", details={"max_bytes": 10})

    def raise_unexpected() -> None:
        raise RuntimeError("secret internal detail")

    def needs_int(limit: int = Query(...)) -> dict:
        return {"limit": limit}

    app.add_api_route("/api/_test/app-error", raise_app_error)
    app.add_api_route("/api/_test/crash", raise_unexpected)
    app.add_api_route("/api/_test/validate", needs_int)
    return TestClient(app)


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = ErrorResponse.model_validate(response.json())  # shape is always the same
    assert body.error.code == code
    assert body.error.request_id == response.headers["x-request-id"]
    return response.json()["error"]


def test_app_error(client) -> None:
    error = assert_error(client.get("/api/_test/app-error"), 413, "file_too_large")
    assert error["message"] == "Too big."
    assert error["details"] == {"max_bytes": 10}


def test_unknown_path_is_404(client) -> None:
    assert_error(client.get("/api/does-not-exist"), 404, "not_found")


def test_wrong_method_is_405(client) -> None:
    assert_error(client.post("/api/health"), 405, "method_not_allowed")


def test_validation_error_lists_fields(client) -> None:
    error = assert_error(client.get("/api/_test/validate?limit=abc"), 422, "validation_error")
    assert error["details"][0]["location"] == ["query", "limit"]


def test_unexpected_error_hides_details_but_logs_them(client, caplog) -> None:
    with caplog.at_level(logging.ERROR):
        error = assert_error(client.get("/api/_test/crash"), 500, "internal_error")
    assert "secret internal detail" not in error["message"]
    assert "secret internal detail" in caplog.text  # still visible to the developer


def test_errors_keep_cors_headers(client) -> None:
    response = client.get("/api/_test/crash", headers={"Origin": "http://localhost:3000"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_incoming_request_id_is_reused(client) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"


def test_unsafe_incoming_request_id_is_replaced(client) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert response.headers["x-request-id"] != "bad id\nwith newline"
