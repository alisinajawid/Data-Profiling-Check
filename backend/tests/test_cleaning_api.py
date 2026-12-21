"""A2: preview, approve and apply through the API; versions, history and safety rules."""

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings
from tests.test_datasets import ALICE, BOB, CONFIGS, SECRET, auth, upload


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


DEDUPE_KEY = {"operation": "remove_duplicates", "columns": ["record_id"]}
FILL_CATEGORY = {
    "operation": "handle_missing",
    "column": "category",
    "strategy": "fill",
    "fill_value": "unknown",
}
UPPER_CATEGORY = {"operation": "change_case", "columns": ["category"], "case": "upper"}


def new_dataset(client: TestClient, user: uuid.UUID = ALICE) -> str:
    response = upload(client, user)
    assert response.status_code == 201
    return response.json()["id"]


def preview(client: TestClient, dataset: str, steps: list, version: int = 1, user: uuid.UUID = ALICE):
    return client.post(
        f"/api/datasets/{dataset}/preview", json={"version": version, "steps": steps}, headers=auth(user)
    )


def apply(client, dataset, steps, version=1, preview_id=None, confirm=False, user=ALICE):
    if preview_id is None:
        preview_id = preview(client, dataset, steps, version, user).json()["preview_id"]
    return client.post(
        f"/api/datasets/{dataset}/apply",
        json={"version": version, "steps": steps, "preview_id": preview_id, "confirm_data_removal": confirm},
        headers=auth(user),
    )


def rows(client, dataset, version=None, user=ALICE, **params):
    if version:
        params["version"] = version
    return client.get(f"/api/datasets/{dataset}/rows", params=params, headers=auth(user))


# ---------------------------------------------------------------- operations


def test_operations_are_listed_with_their_parameter_schemas(client) -> None:
    response = client.get("/api/operations")
    assert response.status_code == 200
    operations = {op["name"]: op for op in response.json()}
    assert len(operations) == 10
    assert operations["remove_empty_rows"]["removes_data"] == "always"
    assert operations["trim_whitespace"]["removes_data"] == "never"
    assert "columns" in operations["change_case"]["parameters_schema"]["properties"]


# ---------------------------------------------------------------- preview


def test_preview_shows_the_change_and_saves_nothing(client) -> None:
    dataset = new_dataset(client)
    response = preview(client, dataset, [DEDUPE_KEY])
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 1 and body["result_version"] == 2
    assert body["removes_data"] and body["changes_anything"]
    step = body["steps"][0]
    assert step["rows_before"] == 51 and step["rows_after"] == 50
    assert step["removed_rows"][0]["row_number"] == 12
    assert step["removed_rows"][0]["values"]["record_id"] == "R011"
    assert client.get(f"/api/datasets/{dataset}", headers=auth(ALICE)).json()["current_version"] == 1


def test_steps_with_unknown_columns_or_operations_are_refused(client) -> None:
    dataset = new_dataset(client)
    response = preview(client, dataset, [{"operation": "change_case", "columns": ["nope"], "case": "upper"}])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_step"
    assert "record_id" in response.json()["error"]["details"]["available_columns"]

    response = preview(client, dataset, [{"operation": "run_sql", "query": "DROP TABLE datasets"}])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# ---------------------------------------------------------------- apply


def test_apply_creates_a_new_version_and_keeps_the_original(client) -> None:
    dataset = new_dataset(client)
    response = apply(client, dataset, [FILL_CATEGORY])
    assert response.status_code == 201
    body = response.json()
    assert body["dataset"]["current_version"] == 2
    version = body["dataset"]["versions"][-1]
    assert version["parent_number"] == 1 and version["created_by"] == "handle_missing"
    assert (
        body["steps"][0]["cells_changed"] == 1 and body["steps"][0]["parameters"]["fill_value"] == "unknown"
    )

    original = rows(client, dataset, version=1, offset=6, limit=1).json()["rows"][0]
    cleaned = rows(client, dataset, offset=6, limit=1).json()
    assert original["category"] is None and original["_row"] == 7
    assert cleaned["version"] == 2 and cleaned["rows"][0]["category"] == "unknown"


def test_applying_an_outdated_preview_is_refused(client) -> None:
    dataset = new_dataset(client)
    old = preview(client, dataset, [UPPER_CATEGORY]).json()["preview_id"]
    assert apply(client, dataset, [FILL_CATEGORY]).status_code == 201  # the data moves on to version 2

    response = apply(client, dataset, [UPPER_CATEGORY], version=1, preview_id=old)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "version_conflict"
    assert error["details"] == {"your_version": 1, "current_version": 2}
    assert preview(client, dataset, [UPPER_CATEGORY], version=1).status_code == 409


def test_steps_must_be_the_ones_that_were_previewed(client) -> None:
    dataset = new_dataset(client)
    previewed = preview(client, dataset, [UPPER_CATEGORY]).json()["preview_id"]
    response = apply(client, dataset, [FILL_CATEGORY], preview_id=previewed)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "preview_mismatch"


def test_removing_data_needs_confirmation(client) -> None:
    dataset = new_dataset(client)
    response = apply(client, dataset, [DEDUPE_KEY])
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "confirmation_required"
    assert apply(client, dataset, [DEDUPE_KEY], confirm=True).status_code == 201


def test_steps_that_change_nothing_are_not_applied(client) -> None:
    dataset = new_dataset(client)
    step = {"operation": "convert_type", "column": "quantity", "target": "text"}
    response = apply(client, dataset, [step])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "nothing_to_apply"


def test_several_steps_make_one_version_each(client) -> None:
    dataset = new_dataset(client)
    response = apply(client, dataset, [DEDUPE_KEY, FILL_CATEGORY, UPPER_CATEGORY], confirm=True)
    assert response.status_code == 201
    versions = response.json()["dataset"]["versions"]
    assert [(v["number"], v["parent_number"], v["created_by"]) for v in versions] == [
        (1, None, "upload"),
        (2, 1, "remove_duplicates"),
        (3, 2, "handle_missing"),
        (4, 3, "change_case"),
    ]
    assert versions[-1]["row_count"] == 50


def test_checks_run_again_on_the_cleaned_version(client) -> None:
    config = json.loads((CONFIGS / "quality_records.json").read_text())
    dataset = new_dataset(client)
    before = client.post(f"/api/datasets/{dataset}/analyze", json=config, headers=auth(ALICE)).json()
    assert apply(client, dataset, [DEDUPE_KEY, FILL_CATEGORY], confirm=True).status_code == 201
    after = client.post(f"/api/datasets/{dataset}/analyze", json=config, headers=auth(ALICE)).json()

    def failed(report):
        return {c["check_id"] for c in report["quality_checks"] if c["status"] == "failed"}

    assert {"uniqueness.key", "completeness.required"} <= failed(before)
    assert not {"uniqueness.key", "completeness.required"} & failed(after)
    assert after["summary"]["quality_issue_count"] == before["summary"]["quality_issue_count"] - 2
    summaries = client.get(f"/api/datasets/{dataset}", headers=auth(ALICE)).json()["analyses"]
    assert sorted(a["version_number"] for a in summaries) == [1, 3]


# ---------------------------------------------------------------- history, rows, ownership


def test_history_stays_after_the_files_are_deleted(client) -> None:
    dataset = new_dataset(client)
    apply(client, dataset, [FILL_CATEGORY])
    assert client.delete(f"/api/datasets/{dataset}", headers=auth(ALICE)).status_code == 200

    history = client.get(f"/api/datasets/{dataset}/history", headers=auth(ALICE))
    assert history.status_code == 200
    body = history.json()
    assert body["status"] == "deleted" and body["current_version"] == 2
    assert [(s["from_version"], s["to_version"], s["operation"]) for s in body["steps"]] == [
        (1, 2, "handle_missing")
    ]
    assert body["steps"][0]["approved_by"] == str(ALICE)
    assert rows(client, dataset).status_code == 410
    assert preview(client, dataset, [UPPER_CATEGORY], version=2).status_code == 410


def test_rows_are_paged_and_unknown_versions_are_not_found(client) -> None:
    dataset = new_dataset(client)
    page = rows(client, dataset, offset=50, limit=10).json()
    assert page["total_rows"] == 51 and len(page["rows"]) == 1 and page["rows"][0]["_row"] == 51
    assert rows(client, dataset, limit=101).status_code == 422
    assert rows(client, dataset, version=9).status_code == 404


def test_another_user_cannot_preview_apply_or_read(client) -> None:
    dataset = new_dataset(client, ALICE)
    assert preview(client, dataset, [UPPER_CATEGORY], user=BOB).status_code == 404
    real_id = preview(client, dataset, [UPPER_CATEGORY]).json()["preview_id"]
    assert apply(client, dataset, [UPPER_CATEGORY], preview_id=real_id, user=BOB).status_code == 404
    assert client.get(f"/api/datasets/{dataset}/history", headers=auth(BOB)).status_code == 404
    assert rows(client, dataset, user=BOB).status_code == 404
    assert client.get(f"/api/datasets/{dataset}", headers=auth(ALICE)).json()["current_version"] == 1


def test_a_failed_save_leaves_no_new_version_or_file(client, app, monkeypatch) -> None:
    dataset = new_dataset(client)
    storage = app.state.storage
    real_save = storage.save
    calls = {"n": 0}

    def flaky_save(key, frame):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        real_save(key, frame)

    monkeypatch.setattr(storage, "save", flaky_save)
    response = apply(client, dataset, [FILL_CATEGORY, UPPER_CATEGORY])
    assert response.status_code == 500
    monkeypatch.undo()

    assert client.get(f"/api/datasets/{dataset}", headers=auth(ALICE)).json()["current_version"] == 1
    files = sorted(p.name for p in Path(storage.root, dataset).iterdir())
    assert files == ["v1.parquet"]
