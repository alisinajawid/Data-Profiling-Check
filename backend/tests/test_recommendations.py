"""A3: rule-based recommendations: the right findings, safe steps, guarded apply."""

import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.analysis_config import AnalysisConfig
from app.schemas.quality import CheckResult, CheckStatus, Evidence, QualityDimension
from app.services import recommendations as rules
from app.services.profiling import profile_dataset
from tests.conftest import make_settings
from tests.test_datasets import ALICE, BOB, SECRET, auth, upload

EVALUATION = Path(__file__).resolve().parents[2] / "evaluation"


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


def config_of(name: str) -> dict:
    return json.loads((EVALUATION / "configs" / f"{name}.json").read_text(encoding="utf-8"))


CUSTOMERS_CONFIG = {
    "record_id_column": "customer_id",
    "required_columns": ["customer_id"],
    "key_columns": ["customer_id"],
    "type_rules": [{"column": "amount", "expected_type": "numeric"}],
}


def expected(name: str) -> set[tuple[str, tuple[str, ...]]]:
    path = EVALUATION / "ground_truth" / f"recommendations_{name}.json"
    return {(item["rule_id"], tuple(sorted(item["columns"]))) for item in json.loads(path.read_text("utf-8"))}


def found(items: list[dict]) -> set[tuple[str, tuple[str, ...]]]:
    return {(item["rule_id"], tuple(sorted(item["finding"]["columns"]))) for item in items}


def start(client: TestClient, fixture: str, config: dict, user: uuid.UUID = ALICE) -> str:
    response = upload(client, user, fixture)
    assert response.status_code == 201
    dataset = response.json()["id"]
    analyse(client, dataset, config, user)
    return dataset


def analyse(client: TestClient, dataset: str, config: dict, user: uuid.UUID = ALICE):
    response = client.post(f"/api/datasets/{dataset}/analyze", json=config, headers=auth(user))
    assert response.status_code == 201
    return response.json()


def generate(client: TestClient, dataset: str, user: uuid.UUID = ALICE, body: dict | None = None):
    return client.post(f"/api/datasets/{dataset}/recommendations", json=body, headers=auth(user))


def apply_recommendation(client, dataset, item, version, alternative=None, confirm=True, user=ALICE):
    steps = item["steps"] if alternative is None else item["alternatives"][alternative]["steps"]
    previewed = client.post(
        f"/api/datasets/{dataset}/preview", json={"version": version, "steps": steps}, headers=auth(user)
    )
    assert previewed.status_code == 200, previewed.text
    body = {
        "version": version,
        "steps": steps,
        "preview_id": previewed.json()["preview_id"],
        "confirm_data_removal": confirm,
        "recommendation_id": item["id"],
    }
    if alternative is not None:
        body["alternative_index"] = alternative
    return client.post(f"/api/datasets/{dataset}/apply", json=body, headers=auth(user))


def column_values(client, dataset, column, version=None) -> list:
    page = client.get(
        f"/api/datasets/{dataset}/rows",
        params={"limit": 100, **({"version": version} if version else {})},
        headers=auth(ALICE),
    ).json()
    return [row[column] for row in page["rows"]]


# ----------------------------------------------------------------- the right findings


def test_quality_records_gets_exactly_the_expected_recommendations(client) -> None:
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    response = generate(client, dataset)
    assert response.status_code == 200
    items = response.json()["items"]
    assert found(items) == expected("quality_records")
    assert len(items) == len(expected("quality_records"))  # no extras, none twice


def test_messy_customers_gets_exactly_the_expected_recommendations(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    assert found(items) == expected("messy_customers")
    assert len(items) == len(expected("messy_customers"))


def test_every_recommendation_points_to_a_real_finding(client) -> None:
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    report = analyse(client, dataset, config_of("quality_records"))
    items = generate(client, dataset).json()["items"]
    failed = {c["check_id"] for c in report["quality_checks"] if c["status"] == "failed"}
    for item in items:
        finding = item["finding"]
        assert finding["count"] > 0 and finding["rows"] and finding["columns"]
        if finding["kind"] == "quality_check":
            assert finding["id"] in failed
        if finding["kind"] == "anomaly":
            assert report["anomalies"]


def test_fix_recommendations_have_steps_and_review_ones_have_none(client) -> None:
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    for item in generate(client, dataset).json()["items"]:
        if item["kind"] == "fix":
            assert item["steps"]
        else:
            assert item["steps"] == [] and item["alternatives"] == []
            assert item["cells_changed"] == 0 and item["rows_removed"] == 0
        assert item["explanation"] and item["risks"]


def test_the_key_conflict_is_called_out(client) -> None:
    """R011 appears twice with a different category: removing the repeat discards that value."""
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    item = next(i for i in generate(client, dataset).json()["items"] if i["rule_id"] == "duplicate_key")
    assert item["removes_data"] is True and item["rows_removed"] == 1
    assert "category" in item["risks"][0]
    assert item["alternatives"][0]["label"] == "Keep the last row instead"


def test_recommendations_are_ordered_formatting_first_and_review_last(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    order = [i["rule_id"] for i in generate(client, dataset).json()["items"]]
    assert order[0] == "empty_rows"
    assert order.index("stray_whitespace") < order.index("wrong_type")


def test_generating_twice_returns_the_same_saved_recommendations(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    first = generate(client, dataset).json()
    second = generate(client, dataset).json()
    assert [i["id"] for i in first["items"]] == [i["id"] for i in second["items"]]
    listed = client.get(f"/api/datasets/{dataset}/recommendations", headers=auth(ALICE)).json()
    assert [i["id"] for i in listed["items"]] == [i["id"] for i in first["items"]]


def test_a_clean_file_gets_no_recommendations(client, tmp_path: Path) -> None:
    clean = tmp_path / "clean.csv"
    clean.write_text("id,name\n1,Aigul\n2,Bakyt\n3,Chyngyz\n", encoding="utf-8")
    with clean.open("rb") as handle:
        response = client.post(
            "/api/datasets", files={"file": ("clean.csv", handle)}, headers=auth(ALICE)
        )
    dataset = response.json()["id"]
    analyse(client, dataset, {})
    assert generate(client, dataset).json()["items"] == []


# ----------------------------------------------------------------- applying


def test_applying_a_recommendation_records_who_proposed_it(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    empty = next(i for i in items if i["rule_id"] == "empty_rows")
    response = apply_recommendation(client, dataset, empty, version=1)
    assert response.status_code == 201, response.text
    step = response.json()["steps"][0]
    assert step["source"] == "rule" and step["recommendation_id"] == empty["id"]
    assert response.json()["dataset"]["current_version"] == 2

    history = client.get(f"/api/datasets/{dataset}/history", headers=auth(ALICE)).json()
    assert history["steps"][0]["recommendation_id"] == empty["id"]
    listed = client.get(f"/api/datasets/{dataset}/recommendations", params={"version": 1}, headers=auth(ALICE))
    saved = next(i for i in listed.json()["items"] if i["id"] == empty["id"])
    assert saved["decision"] == "accepted" and saved["decided_at"] and saved["stale"] is True


def test_after_a_change_the_analysis_must_be_run_again(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    assert apply_recommendation(client, dataset, items[0], version=1).status_code == 201

    stale = generate(client, dataset)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "analysis_required"
    assert stale.json()["error"]["details"]["current_version"] == 2

    analyse(client, dataset, CUSTOMERS_CONFIG)
    fresh = generate(client, dataset).json()
    assert fresh["version"] == 2
    assert "empty_rows" not in {i["rule_id"] for i in fresh["items"]}


def test_following_every_fix_cleans_the_file(client) -> None:
    """Apply the first fix, re-check, repeat: ends with a clean file and no fixes left."""
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    version = 1
    applied = []
    for _ in range(10):
        items = generate(client, dataset).json()["items"]
        fixes = [i for i in items if i["kind"] == "fix" and i["decision"] == "pending"]
        if not fixes:
            break
        assert apply_recommendation(client, dataset, fixes[0], version).status_code == 201
        applied.append(fixes[0]["rule_id"])
        version += 1
        analyse(client, dataset, CUSTOMERS_CONFIG)
    assert applied == [
        "empty_rows",
        "stray_whitespace",
        "spelling_variants",
        "mixed_date_formats",
        "wrong_type",
    ]
    assert generate(client, dataset).json()["items"] == []

    names = column_values(client, dataset, "name")
    assert len(names) == 40
    assert all(n == " ".join(n.split()) for n in names)
    assert set(column_values(client, dataset, "city")) == {"Bishkek", "Osh", "Karakol", "Naryn"}
    dates = column_values(client, dataset, "signup_date")
    assert all(len(d) == 10 and d[4] == "-" and d[7] == "-" for d in dates)
    amounts = column_values(client, dataset, "amount")
    assert "12.5" in amounts and "abc" not in amounts and "12,5" not in amounts
    # the upload itself is untouched
    assert len(column_values(client, dataset, "name", version=1)) == 42


def test_an_alternative_can_be_applied_instead(client) -> None:
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    item = next(i for i in generate(client, dataset).json()["items"] if i["rule_id"] == "missing_required")
    labels = [a["label"] for a in item["alternatives"]]
    assert labels == ["Only mark the empty cells", "Remove these rows"]
    response = apply_recommendation(client, dataset, item, version=1, alternative=1)
    assert response.status_code == 201
    assert response.json()["steps"][0]["rows_after"] == 50  # the row with the empty category is gone


def test_data_removing_recommendations_still_need_confirmation(client) -> None:
    dataset = start(client, "quality_records.csv", config_of("quality_records"))
    item = next(i for i in generate(client, dataset).json()["items"] if i["rule_id"] == "out_of_range")
    assert item["removes_data"] is True
    refused = apply_recommendation(client, dataset, item, version=1, confirm=False)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "confirmation_required"
    again = client.get(f"/api/datasets/{dataset}/recommendations", headers=auth(ALICE)).json()
    assert next(i for i in again["items"] if i["id"] == item["id"])["decision"] == "pending"


# ----------------------------------------------------------------- guardrails


def test_a_recommendation_cannot_approve_different_steps(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    empty = next(i for i in items if i["rule_id"] == "empty_rows")
    other = [{"operation": "change_case", "columns": ["city"], "case": "upper"}]
    previewed = client.post(
        f"/api/datasets/{dataset}/preview", json={"version": 1, "steps": other}, headers=auth(ALICE)
    ).json()
    response = client.post(
        f"/api/datasets/{dataset}/apply",
        json={
            "version": 1,
            "steps": other,
            "preview_id": previewed["preview_id"],
            "recommendation_id": empty["id"],
        },
        headers=auth(ALICE),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "recommendation_mismatch"
    assert client.get(f"/api/datasets/{dataset}/history", headers=auth(ALICE)).json()["steps"] == []


def test_an_unknown_alternative_is_refused(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    item = next(i for i in generate(client, dataset).json()["items"] if i["rule_id"] == "empty_rows")
    steps = item["steps"]
    previewed = client.post(
        f"/api/datasets/{dataset}/preview", json={"version": 1, "steps": steps}, headers=auth(ALICE)
    ).json()
    response = client.post(
        f"/api/datasets/{dataset}/apply",
        json={
            "version": 1,
            "steps": steps,
            "preview_id": previewed["preview_id"],
            "recommendation_id": item["id"],
            "alternative_index": 3,
        },
        headers=auth(ALICE),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "recommendation_mismatch"


def test_a_dismissed_recommendation_cannot_be_applied_and_data_is_unchanged(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    item = generate(client, dataset).json()["items"][0]
    rejected = client.post(
        f"/api/datasets/{dataset}/recommendations/{item['id']}/reject", headers=auth(ALICE)
    )
    assert rejected.status_code == 200 and rejected.json()["decision"] == "rejected"
    assert client.get(f"/api/datasets/{dataset}/history", headers=auth(ALICE)).json()["current_version"] == 1

    response = apply_recommendation(client, dataset, item, version=1)
    assert response.status_code == 409 and response.json()["error"]["code"] == "recommendation_closed"
    twice = client.post(f"/api/datasets/{dataset}/recommendations/{item['id']}/reject", headers=auth(ALICE))
    assert twice.status_code == 409 and twice.json()["error"]["code"] == "recommendation_closed"


def test_a_dismissed_suggestion_stays_dismissed_after_the_next_step(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    spelling = next(i for i in items if i["rule_id"] == "spelling_variants")
    empty = next(i for i in items if i["rule_id"] == "empty_rows")
    client.post(f"/api/datasets/{dataset}/recommendations/{spelling['id']}/reject", headers=auth(ALICE))
    assert apply_recommendation(client, dataset, empty, version=1).status_code == 201
    analyse(client, dataset, CUSTOMERS_CONFIG)
    again = generate(client, dataset).json()["items"]
    carried = next(i for i in again if i["rule_id"] == "spelling_variants")
    assert carried["decision"] == "rejected" and carried["id"] != spelling["id"]
    # other suggestions are not affected
    whitespace = next(i for i in again if i["rule_id"] == "stray_whitespace")
    assert whitespace["decision"] == "pending"


def test_an_accepted_recommendation_cannot_be_used_twice(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    item = generate(client, dataset).json()["items"][0]
    assert apply_recommendation(client, dataset, item, version=1).status_code == 201
    again = apply_recommendation(client, dataset, item, version=2)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "recommendation_closed"


def test_a_recommendation_for_an_old_version_is_refused(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    items = generate(client, dataset).json()["items"]
    assert apply_recommendation(client, dataset, items[0], version=1).status_code == 201
    # items[1] was made for version 1: it cannot be used on version 2
    old = apply_recommendation(client, dataset, items[1], version=2)
    assert old.status_code == 409
    assert old.json()["error"]["code"] == "recommendation_mismatch"


def test_an_alternative_index_without_a_recommendation_is_refused(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    steps = [{"operation": "remove_empty_rows"}]
    previewed = client.post(
        f"/api/datasets/{dataset}/preview", json={"version": 1, "steps": steps}, headers=auth(ALICE)
    ).json()
    response = client.post(
        f"/api/datasets/{dataset}/apply",
        json={"version": 1, "steps": steps, "preview_id": previewed["preview_id"], "alternative_index": 0},
        headers=auth(ALICE),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "recommendation_mismatch"


def test_recommendations_need_a_report_of_the_current_version(client) -> None:
    response = upload(client, ALICE, "messy_customers.csv")
    dataset = response.json()["id"]
    assert client.get(f"/api/datasets/{dataset}/recommendations", headers=auth(ALICE)).json()["items"] == []
    result = generate(client, dataset)
    if result.status_code == 409:
        assert result.json()["error"]["code"] == "analysis_required"
    else:  # the upload already saved a report
        assert result.json()["version"] == 1


def test_a_report_of_another_version_is_refused(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    first = generate(client, dataset).json()
    item = first["items"][0]
    assert apply_recommendation(client, dataset, item, version=1).status_code == 201
    response = generate(client, dataset, body={"analysis_id": first["analysis_id"]})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "analysis_required"


# ----------------------------------------------------------------- ownership


def test_nobody_else_can_see_or_use_my_recommendations(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    item = generate(client, dataset).json()["items"][0]
    assert generate(client, dataset, user=BOB).status_code == 404
    assert client.get(f"/api/datasets/{dataset}/recommendations", headers=auth(BOB)).status_code == 404
    rejected = client.post(f"/api/datasets/{dataset}/recommendations/{item['id']}/reject", headers=auth(BOB))
    assert rejected.status_code == 404

    # Bob cannot borrow Alice's recommendation id for a dataset of his own
    mine = upload(client, BOB, "messy_customers.csv").json()["id"]
    steps = [{"operation": "remove_empty_rows"}]
    previewed = client.post(
        f"/api/datasets/{mine}/preview", json={"version": 1, "steps": steps}, headers=auth(BOB)
    ).json()
    response = client.post(
        f"/api/datasets/{mine}/apply",
        json={
            "version": 1,
            "steps": steps,
            "preview_id": previewed["preview_id"],
            "recommendation_id": item["id"],
        },
        headers=auth(BOB),
    )
    assert response.status_code == 404
    assert client.get(f"/api/datasets/{dataset}/recommendations", headers=auth(ALICE)).json()["items"][0][
        "decision"
    ] == "pending"


def test_requests_without_a_token_are_refused(client) -> None:
    dataset = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    assert client.post(f"/api/datasets/{dataset}/recommendations").status_code == 401


# ----------------------------------------------------------------- the rules themselves


def report_for(frame: pd.DataFrame, checks: list[CheckResult] | None = None, config=None):
    return SimpleNamespace(
        profile=profile_dataset(frame),
        config=config or AnalysisConfig(),
        quality_checks=checks or [],
        anomalies=[],
    )


def text_frame(**columns: list) -> pd.DataFrame:
    return pd.DataFrame({k: pd.Series(v, dtype=object) for k, v in columns.items()})


def drafts_for(frame: pd.DataFrame, checks=None, config=None) -> dict[str, rules.Draft]:
    return {d.rule_id: d for d in rules.collect(report_for(frame, checks, config), frame)}


def failed(check_id: str, column: str | None, rule: str, evidence: list[Evidence], truncated=False, count=None):
    return CheckResult(
        check_id=check_id,
        dimension=QualityDimension.VALIDITY,
        column=column,
        rule=rule,
        status=CheckStatus.FAILED,
        evaluated_count=10,
        failed_count=count if count is not None else len(evidence),
        evidence=evidence,
        evidence_truncated=truncated,
    )


def test_a_time_of_day_difference_is_not_a_date_format_mix() -> None:
    frame = text_frame(d=["2026-01-01", "2026-01-02 10:00:00", "2026-01-03", "2026-01-04 08:30:00", "2026-01-05"])
    assert "mixed_date_formats" not in drafts_for(frame)


def test_real_date_format_mix_is_found_with_the_main_format() -> None:
    frame = text_frame(d=["2026-01-01", "2026-01-02", "2026-01-03", "04.01.2026", "2026-01-05", "2026-01-06"])
    draft = drafts_for(frame)["mixed_date_formats"]
    assert draft.steps[0]["output_format"] == "YYYY-MM-DD"
    assert draft.finding.rows == [4] and draft.finding.count == 1


def test_a_column_that_is_mostly_not_dates_is_left_alone() -> None:
    frame = text_frame(d=["2026-01-01", "04.01.2026", "hello", "world", "again", "more"])
    assert "mixed_date_formats" not in drafts_for(frame)


def test_numeric_columns_are_not_scanned_for_dates() -> None:
    frame = text_frame(n=["20260101", "20260102", "20260103", "20260104", "20260105", "20260106"])
    assert "mixed_date_formats" not in drafts_for(frame)


def test_spelling_variants_map_to_the_most_common_spelling() -> None:
    frame = text_frame(city=(["Osh"] * 6 + ["osh"] + ["Bishkek"] * 7 + ["BISHKEK"] + ["Naryn"] * 5) * 2)
    step = drafts_for(frame)["spelling_variants"].steps[0]
    assert step["mapping"] == {"osh": "Osh", "BISHKEK": "Bishkek"}


def test_unique_values_are_not_spelling_variants() -> None:
    frame = text_frame(city=["Osh", "Bishkek", "Naryn"] * 8)
    assert "spelling_variants" not in drafts_for(frame)


def test_whitespace_names_every_affected_column_only() -> None:
    frame = text_frame(a=["x ", "y", "z"], b=["1", "2", "3"], c=[" p", "q", "r"])
    draft = drafts_for(frame)["stray_whitespace"]
    assert draft.steps[0]["columns"] == ["a", "c"] and draft.finding.count == 2


def test_empty_rows_are_found_and_not_double_counted_as_missing() -> None:
    frame = text_frame(id=["1", None, "3", ""], name=["a", None, "c", "  "])
    check = failed(
        "completeness.required",
        "id",
        "id is required",
        [
            Evidence(row_number=2, column="id", reason="value is missing"),
            Evidence(row_number=4, column="id", reason="value is missing"),
        ],
    )
    drafts = drafts_for(frame, [check])
    assert drafts["empty_rows"].finding.rows == [2, 4]
    assert "missing_required" not in drafts  # both missing cells are in empty rows


def test_a_missing_numeric_value_is_marked_not_filled() -> None:
    frame = text_frame(qty=["1", "2", None, "4", "5"], tag=["a", "b", "c", "d", "e"])
    check = failed(
        "completeness.required",
        "qty",
        "qty is required",
        [Evidence(row_number=3, column="qty", reason="value is missing")],
    )
    draft = drafts_for(frame, [check])["missing_required"]
    assert draft.steps[0]["strategy"] == "flag"
    assert [a[0] for a in draft.alternatives] == ["Remove these rows"]


def test_truncated_evidence_never_becomes_value_steps() -> None:
    frame = text_frame(q=["5000", "6000", "1"])
    check = failed(
        "validity.range",
        "q",
        "q must be between 0 and 1000",
        [Evidence(row_number=1, column="q", value="5000", reason="out of range")],
        truncated=True,
        count=2,
    )
    draft = rules.rule_out_of_range(check, rules.Context(report_for(frame, [check]), frame))
    assert draft is not None and draft.kind == "review" and draft.steps == []


def test_too_many_distinct_bad_values_become_a_review() -> None:
    values = [str(5000 + i) for i in range(8)]
    frame = text_frame(q=values + ["1"])
    check = failed(
        "validity.range",
        "q",
        "q must be between 0 and 1000",
        [Evidence(row_number=i + 1, column="q", value=v, reason="out of range") for i, v in enumerate(values)],
    )
    draft = rules.rule_out_of_range(check, rules.Context(report_for(frame, [check]), frame))
    assert draft is not None and draft.kind == "review"


def test_decimal_commas_are_rewritten_and_other_text_is_emptied() -> None:
    frame = text_frame(a=["1.5", "12,5", "abc", "2"])
    check = failed(
        "validity.type",
        "a",
        "a should be numeric",
        [
            Evidence(row_number=2, column="a", value="12,5", reason="'12,5' is not a number"),
            Evidence(row_number=3, column="a", value="abc", reason="'abc' is not a number"),
        ],
    )
    draft = rules.rule_wrong_type(check, rules.Context(report_for(frame, [check]), frame))
    assert draft is not None and draft.kind == "fix"
    assert draft.steps[0]["to_value"] == "12.5"
    assert draft.steps[1]["to_value"] == "" and draft.steps[1]["from_value"] == "abc"


def range_check(column: str, value: str) -> CheckResult:
    return failed(
        "validity.range",
        column,
        f"{column} must be between 0 and 1000",
        [Evidence(row_number=1, column=column, value=value, reason="out of range")],
    )


def test_build_turns_steps_that_cannot_run_into_a_review() -> None:
    frame = text_frame(q=["1", "2"])
    built = rules.build(report_for(frame, [range_check("gone", "5000")]), frame)
    assert len(built) == 1
    assert built[0].kind == "review" and built[0].steps == []
    assert "No safe automatic step" in built[0].risks[-1]


def test_build_drops_recommendations_that_would_change_nothing() -> None:
    frame = text_frame(q=["1", "2"])  # the value named by the check is not in the data
    assert rules.build(report_for(frame, [range_check("q", "5000")]), frame) == []


def test_a_key_that_repeats_only_exact_copies_is_one_recommendation() -> None:
    frame = text_frame(id=["1", "2", "2", "3"], v=["a", "b", "b", "c"])
    dupes = failed(
        "uniqueness.duplicate_rows",
        None,
        "no duplicate rows",
        [Evidence(row_number=3, reason="identical to row 2")],
    )
    key = failed(
        "uniqueness.key",
        "id",
        "id must be unique",
        [Evidence(row_number=3, column="id", value="2", reason="duplicate of row 2")],
    )
    assert set(drafts_for(frame, [dupes, key])) == {"duplicate_rows"}


def test_two_parallel_requests_both_get_the_recommendations(app, client) -> None:
    """Found by the new UI: the overview and the Clean tab asked at the same moment and one got a 500."""
    import uuid as _uuid

    from app.db.models import Dataset
    from app.services import recommendation_store

    dataset_id = start(client, "messy_customers.csv", CUSTOMERS_CONFIG)
    factory, storage = app.state.session_factory, app.state.storage
    with factory() as first, factory() as second:
        mine = first.get(Dataset, _uuid.UUID(dataset_id))
        theirs = second.get(Dataset, _uuid.UUID(dataset_id))
        assert mine.recommendations == [] and theirs.recommendations == []  # both loaded before either saved
        saved = recommendation_store.generate(second, storage, theirs)
        late = recommendation_store.generate(first, storage, mine)  # would hit the unique key
    assert [r.id for r in late.items] == [r.id for r in saved.items] and saved.items
    assert generate(client, dataset_id).status_code == 200


def test_marked_empty_cells_are_not_marked_a_second_time() -> None:
    frame = text_frame(q=["5", None, "7", "8"], q_missing=["false", "true", "false", "false"])
    check = failed("completeness.required", "q", "q is required", [Evidence(row_number=2, column="q", reason="empty")])
    built = rules.build(report_for(frame, [check]), frame)
    assert [(b.kind, b.steps) for b in built if b.rule_id == "missing_required"] == [("review", [])]


def test_a_single_wrong_value_reads_as_singular(client: TestClient) -> None:
    csv = "id,joined\n" + "".join(f"{i},2026-01-{i:02d}\n" for i in range(1, 20)) + "20,unknown\n"
    files = {"file": ("joined.csv", csv.encode())}
    dataset = client.post("/api/datasets", files=files, headers=auth(ALICE)).json()
    client.post(f"/api/datasets/{dataset['id']}/analyze", headers=auth(ALICE))
    items = client.post(f"/api/datasets/{dataset['id']}/recommendations", headers=auth(ALICE)).json()["items"]
    titles = [item["title"] for item in items if item["rule_id"] == "wrong_type"]
    assert titles == ["Fix 1 value that does not fit joined"]
