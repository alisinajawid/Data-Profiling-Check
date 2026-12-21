"""A1: sign-in, workspaces, dataset sessions, versions, expiry and saved analyses."""

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.schemas import AnalysisReport
from app.services.datasets import expire_datasets
from tests.conftest import make_settings

FIXTURES = Path(__file__).resolve().parents[2] / "evaluation" / "fixtures"
CONFIGS = Path(__file__).resolve().parents[2] / "evaluation" / "configs"
SECRET = "test-secret-with-at-least-32-characters!!"
ALICE, BOB = uuid.uuid4(), uuid.uuid4()


def token(user: uuid.UUID, **overrides) -> str:
    claims = {
        "sub": str(user),
        "aud": "authenticated",
        "email": f"{user.hex[:6]}@example.com",
        "exp": int(time.time()) + 3600,
        **overrides,
    }
    return jwt.encode(claims, SECRET, algorithm="HS256")


def auth(user: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(user)}"}


@pytest.fixture
def app(tmp_path: Path):
    return create_app(
        make_settings(
            upload_tmp_dir=tmp_path / "uploads",
            dataset_storage_dir=tmp_path / "datasets",
            auth_mode="supabase",
            supabase_jwt_secret=SECRET,
        )
    )


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def upload(client: TestClient, user: uuid.UUID, fixture: str = "quality_records.csv", **form):
    with (FIXTURES / fixture).open("rb") as handle:
        return client.post(
            "/api/datasets", files={"file": (fixture, handle)}, data=form, headers=auth(user)
        )


def storage_root(app) -> Path:
    return app.state.storage.root


# ----------------------------------------------------------------- sign-in


def test_requests_without_a_token_are_refused(client) -> None:
    response = client.get("/api/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize(
    "bad",
    [
        token(ALICE, exp=int(time.time()) - 10),  # expired
        token(ALICE, aud="anon"),  # meant for another audience
        jwt.encode({"sub": str(ALICE), "aud": "authenticated", "exp": int(time.time()) + 60}, "x" * 40, "HS256"),
        "not-a-token",
    ],
)
def test_invalid_tokens_are_refused(client, bad: str) -> None:
    response = client.get("/api/me", headers={"Authorization": f"Bearer {bad}"})
    assert response.status_code == 401


def test_me_creates_one_default_workspace(client) -> None:
    first = client.get("/api/me", headers=auth(ALICE)).json()
    second = client.get("/api/me", headers=auth(ALICE)).json()
    assert first["user_id"] == str(ALICE)
    assert first["auth_mode"] == "supabase"
    assert [w["name"] for w in second["workspaces"]] == ["My workspace"]


def test_dev_mode_needs_no_token(tmp_path: Path) -> None:
    settings = make_settings(dataset_storage_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        body = client.get("/api/me").json()
    assert body["auth_mode"] == "dev"
    assert body["user_id"] == str(settings.dev_user_id)


# ----------------------------------------------------------------- upload, versions, analyses


def test_upload_creates_version_one(client, app) -> None:
    response = upload(client, ALICE)
    assert response.status_code == 201, response.text
    dataset = response.json()
    assert (dataset["status"], dataset["current_version"]) == ("active", 1)
    version = dataset["versions"][0]
    assert (version["number"], version["parent_number"], version["created_by"]) == (1, None, "upload")
    assert version["row_count"] == 51
    assert (storage_root(app) / dataset["id"] / "v1.parquet").exists()
    expires = datetime.fromisoformat(dataset["expires_at"].replace("Z", "+00:00"))
    assert timedelta(hours=23) < expires - datetime.now(timezone.utc) <= timedelta(hours=24)


def test_analysis_is_saved_and_reopened_unchanged(client) -> None:
    dataset = upload(client, ALICE).json()
    config = json.loads((CONFIGS / "quality_records.json").read_text())
    response = client.post(f"/api/datasets/{dataset['id']}/analyze", json=config, headers=auth(ALICE))
    assert response.status_code == 201, response.text
    report = AnalysisReport.model_validate(response.json())
    assert report.summary.quality_issue_count == 5  # same result as the one-off endpoint

    reopened = client.get(f"/api/analyses/{report.report_id}", headers=auth(ALICE))
    assert AnalysisReport.model_validate(reopened.json()) == report

    listed = client.get(f"/api/datasets/{dataset['id']}", headers=auth(ALICE)).json()
    summary = listed["analyses"][0]
    assert (summary["id"], summary["quality_issue_count"]) == (str(report.report_id), 5)


def test_stored_version_gives_the_same_profile_as_the_upload(client) -> None:
    with (FIXTURES / "quality_records.xlsx").open("rb") as handle:
        one_off = client.post(
            "/api/analyses", files={"file": ("q.xlsx", handle)}, headers=auth(ALICE)
        ).json()
    dataset = upload(client, ALICE, "quality_records.xlsx").json()
    saved = client.post(f"/api/datasets/{dataset['id']}/analyze", headers=auth(ALICE)).json()
    assert saved["profile"] == one_off["profile"]  # nothing lost in the Parquet round trip
    assert saved["quality_checks"] == one_off["quality_checks"]


def test_history_lists_newest_first(client) -> None:
    upload(client, ALICE, "quality_records.csv")
    upload(client, ALICE, "numeric_anomalies.csv")
    body = client.get("/api/datasets", headers=auth(ALICE)).json()
    assert body["total"] == 2
    assert [d["file_name"] for d in body["items"]] == ["numeric_anomalies.csv", "quality_records.csv"]


def test_upload_errors_still_use_the_error_format(client) -> None:
    response = client.post(
        "/api/datasets", files={"file": ("notes.txt", b"hello")}, headers=auth(ALICE)
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


# ----------------------------------------------------------------- isolation between users


def test_another_user_cannot_see_or_touch_a_dataset(client) -> None:
    dataset = upload(client, ALICE).json()
    report = client.post(f"/api/datasets/{dataset['id']}/analyze", headers=auth(ALICE)).json()
    dataset_id, analysis_id = dataset["id"], report["report_id"]

    for method, path in [
        ("get", f"/api/datasets/{dataset_id}"),
        ("post", f"/api/datasets/{dataset_id}/analyze"),
        ("delete", f"/api/datasets/{dataset_id}"),
        ("get", f"/api/analyses/{analysis_id}"),
    ]:
        response = client.request(method, path, headers=auth(BOB))
        assert response.status_code == 404, (method, path)  # same as "does not exist"

    assert client.get("/api/datasets", headers=auth(BOB)).json()["total"] == 0
    assert client.get(f"/api/datasets/{dataset_id}", headers=auth(ALICE)).json()["status"] == "active"


def test_cannot_upload_into_another_users_workspace(client) -> None:
    alice_workspace = client.get("/api/me", headers=auth(ALICE)).json()["workspaces"][0]["id"]
    response = upload(client, BOB, workspace_id=alice_workspace)
    assert response.status_code == 404


def test_workspaces_keep_datasets_apart(client) -> None:
    second = client.post("/api/workspaces", json={"name": "Client A"}, headers=auth(ALICE)).json()
    upload(client, ALICE, workspace_id=second["id"])
    upload(client, ALICE)  # default workspace
    in_second = client.get(f"/api/datasets?workspace_id={second['id']}", headers=auth(ALICE)).json()
    assert in_second["total"] == 1


# ----------------------------------------------------------------- expiry and deletion


def test_expired_datasets_lose_their_files_but_keep_reports(client, app) -> None:
    dataset = upload(client, ALICE).json()
    report = client.post(f"/api/datasets/{dataset['id']}/analyze", headers=auth(ALICE)).json()

    later = datetime.now(timezone.utc) + timedelta(hours=25)
    with app.state.session_factory() as db:
        assert expire_datasets(db, app.state.storage, now=later) == 1

    assert not (storage_root(app) / dataset["id"]).exists()
    assert client.get(f"/api/datasets/{dataset['id']}", headers=auth(ALICE)).json()["status"] == "expired"
    response = client.post(f"/api/datasets/{dataset['id']}/analyze", headers=auth(ALICE))
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "dataset_expired"
    assert client.get(f"/api/analyses/{report['report_id']}", headers=auth(ALICE)).status_code == 200


def test_expiry_is_also_checked_on_access(tmp_path: Path) -> None:
    settings = make_settings(dataset_storage_dir=tmp_path, dataset_ttl_hours=0.0000001)
    with TestClient(create_app(settings)) as client:
        with (FIXTURES / "numeric_anomalies.csv").open("rb") as handle:
            dataset = client.post("/api/datasets", files={"file": ("n.csv", handle)}).json()
        time.sleep(0.01)
        assert client.post(f"/api/datasets/{dataset['id']}/analyze").status_code == 410
    assert not (tmp_path / dataset["id"]).exists()


def test_delete_removes_files_now_and_is_repeatable(client, app) -> None:
    dataset = upload(client, ALICE).json()
    first = client.delete(f"/api/datasets/{dataset['id']}", headers=auth(ALICE))
    second = client.delete(f"/api/datasets/{dataset['id']}", headers=auth(ALICE))
    assert first.json()["status"] == second.json()["status"] == "deleted"
    assert not (storage_root(app) / dataset["id"]).exists()


# ----------------------------------------------------------------- settings safety


def test_production_refuses_dev_sign_in(monkeypatch) -> None:
    for name in ("ENVIRONMENT", "DATABASE_URL", "AUTH_MODE"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError, match="AUTH_MODE=supabase"):
        Settings(_env_file=None, environment="production", database_url="postgresql://x/y")
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None, environment="production", auth_mode="supabase", supabase_url="https://x.supabase.co")


def test_supabase_mode_needs_keys() -> None:
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(_env_file=None, auth_mode="supabase")


@pytest.mark.parametrize("url", ["postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db"])
def test_supabase_urls_use_the_psycopg_driver(url: str) -> None:
    assert Settings(_env_file=None, database_url=url).sqlalchemy_url == "postgresql+psycopg://u:p@h:5432/db"
