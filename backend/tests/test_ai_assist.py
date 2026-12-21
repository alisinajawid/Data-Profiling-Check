"""A7: AI-suggested rules and questions about the data. A9: a daily limit on AI requests.

All offline: the model is a scripted FakeProvider.
"""

import json

from app.llm.errors import ProviderError
from tests.test_cleaning_api import app, client, new_dataset  # noqa: F401
from tests.test_datasets import ALICE, BOB, auth
from tests.test_recommendations import analyse
from tests.test_plan import ask, ready, script


def suggest(client, dataset, user=ALICE):
    return client.post(f"/api/datasets/{dataset}/rules/suggest", headers=auth(user))


def question(client, dataset, text="Which column has the most problems?", user=ALICE):
    return client.post(f"/api/datasets/{dataset}/ask", json={"question": text}, headers=auth(user))


RULES = {
    "required_columns": ["record_id", "nope"],
    "key_columns": ["record_id"],
    "range_rules": [
        {"column": "quantity", "min": 0, "max": 1000, "why": "Quantities are small counts."},
        {"column": "category", "min": 0, "max": 5, "why": "not numeric"},
        {"column": "total", "min": 10, "max": 1, "why": "backwards"},
    ],
    "date_rules": [
        {"column": "event_date", "format": "YYYY-MM-DD", "why": "All dates use this form."},
        {"column": "event_date", "format": "%s; drop table", "why": "bad format"},
    ],
    "why": {"required_columns": "Every record needs an id.", "key_columns": "Ids identify records."},
}


def test_suggested_rules_keep_only_what_fits_the_data(app, client) -> None:
    dataset = ready(client)
    script(app, json.dumps(RULES))
    body = suggest(client, dataset).json()
    assert body["status"] == "ok"
    config = body["config"]
    assert config["required_columns"] == ["record_id"]
    assert config["key_columns"] == ["record_id"]
    assert config["range_rules"] == [{"column": "quantity", "min": 0.0, "max": 1000.0}]
    assert config["date_rules"] == [{"column": "event_date", "format": "%Y-%m-%d"}]
    assert {d["rule"] for d in body["dropped"]} >= {"required: nope", "range: category", "range: total"}
    assert any("small counts" in r["why"] for r in body["reasons"])


def test_suggested_rules_change_nothing_and_can_be_used(app, client) -> None:
    dataset = ready(client)
    script(app, json.dumps(RULES))
    config = suggest(client, dataset).json()["config"]
    checked = client.post(f"/api/datasets/{dataset}/analyze", json=config, headers=auth(ALICE))
    assert checked.status_code == 201


def test_rules_need_a_report_first(app, client) -> None:
    dataset = new_dataset(client)
    script(app, json.dumps(RULES))
    response = suggest(client, dataset)
    assert response.status_code == 409 and response.json()["error"]["code"] == "analysis_required"


def test_an_answer_is_plain_text_and_marked_as_ai(app, client) -> None:
    dataset = ready(client)
    script(app, json.dumps({"answer": "<b>quantity</b> has 1 value out of range; mail me at a@b.com"}))
    body = question(client, dataset).json()
    assert body["status"] == "ok"
    assert "<b>" not in body["answer"] and "a@b.com" not in body["answer"]
    assert body["provider"] and body["model"]


def test_the_question_and_cells_reach_the_model_masked(app, client) -> None:
    dataset = ready(client)
    provider = script(app, json.dumps({"answer": "ok"}))
    question(client, dataset, "is jane.doe@example.com in the file?")
    sent = " ".join(m.content for m in provider.calls[-1].messages)
    assert "jane.doe@example.com" not in sent


def test_other_users_cannot_ask_about_my_data(app, client) -> None:
    dataset = ready(client)
    script(app, json.dumps({"answer": "ok"}))
    assert question(client, dataset, user=BOB).status_code == 404
    assert suggest(client, dataset, user=BOB).status_code == 404


def test_no_provider_means_a_clear_message_not_an_error(app, client) -> None:
    dataset = ready(client)
    script(app, ProviderError("unavailable", "down"))
    body = question(client, dataset).json()
    assert body["status"] == "unavailable" and body["answer"] == ""


def test_ai_requests_stop_at_the_daily_limit(app, client) -> None:
    app.state.settings.ai_daily_limit = 2
    dataset = ready(client)
    script(app, json.dumps({"answer": "one"}), json.dumps({"answer": "two"}), json.dumps({"answer": "three"}))
    assert question(client, dataset).status_code == 200
    assert question(client, dataset).status_code == 200
    third = question(client, dataset)
    assert third.status_code == 429 and third.json()["error"]["code"] == "ai_limit_reached"
    assert ask(client, dataset).status_code == 429


def test_the_limit_is_per_user(app, client) -> None:
    app.state.settings.ai_daily_limit = 1
    mine = ready(client)
    theirs = new_dataset(client, user=BOB)
    analyse(client, theirs, {}, BOB)
    script(app, json.dumps({"answer": "one"}), json.dumps({"answer": "two"}))
    assert question(client, mine).status_code == 200
    assert question(client, theirs, user=BOB).status_code == 200
