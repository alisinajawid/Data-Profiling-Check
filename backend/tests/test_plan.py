"""A6: a plain-language request becomes a checked, previewable plan. All offline."""

import json

from app.llm.errors import ProviderError
from app.llm.gateway import LLMGateway
from app.llm.providers import FakeProvider
from tests.test_cleaning_api import app, client, new_dataset, preview  # noqa: F401
from tests.test_datasets import ALICE, BOB, CONFIGS, auth
from tests.test_recommendations import analyse

DEDUPE = {"operation": "remove_duplicates", "columns": ["record_id"]}
DATES = {"operation": "standardize_dates", "column": "event_date"}


def script(app, *answers):
    provider = FakeProvider(script=list(answers))
    app.state.gateway = LLMGateway([provider], max_attempts=1, sleep=lambda _: None)
    return provider


def answer(*steps, **extra) -> str:
    return json.dumps({"steps": list(steps), "explanation": "Does what was asked.", **extra})


def ask(client, dataset, request="remove duplicate ids and fix the dates", user=ALICE):
    return client.post(f"/api/datasets/{dataset}/plan", json={"request": request}, headers=auth(user))


def ready(client) -> str:
    dataset = new_dataset(client)
    analyse(client, dataset, json.loads((CONFIGS / "quality_records.json").read_text()))
    return dataset


def test_a_valid_plan_can_be_previewed_and_applied_as_ai(app, client) -> None:
    dataset = ready(client)
    script(app, answer(DEDUPE, DATES))
    body = ask(client, dataset).json()
    assert body["status"] == "ok"
    assert [s["operation"] for s in body["steps"]] == ["remove_duplicates", "standardize_dates"]
    assert body["removes_data"] is True

    checked = preview(client, dataset, body["steps"])
    assert checked.status_code == 200
    applied = client.post(
        f"/api/datasets/{dataset}/apply",
        json={
            "version": 1,
            "steps": body["steps"],
            "preview_id": checked.json()["preview_id"],
            "confirm_data_removal": True,
            "recommendation_id": body["recommendation_id"],
        },
        headers=auth(ALICE),
    )
    assert applied.status_code == 201
    assert {s["source"] for s in applied.json()["steps"]} == {"ai"}


def test_nothing_changes_until_the_user_applies(app, client) -> None:
    dataset = ready(client)
    script(app, answer(DEDUPE))
    ask(client, dataset)
    assert client.get(f"/api/datasets/{dataset}", headers=auth(ALICE)).json()["current_version"] == 1


def test_plans_do_not_hide_the_other_suggestions(app, client) -> None:
    dataset = ready(client)
    url = f"/api/datasets/{dataset}/recommendations"
    before = client.post(url, headers=auth(ALICE)).json()["items"]
    script(app, answer(DEDUPE))
    ask(client, dataset)
    after = client.get(url, headers=auth(ALICE)).json()["items"]
    assert [i["id"] for i in after] == [i["id"] for i in before]


def blocked(app, client, *steps, request="clean it"):
    dataset = ready(client)
    script(app, answer(*steps))
    body = ask(client, dataset, request).json()
    assert body["status"] == "blocked"
    assert body["steps"] == [] and body["recommendation_id"] is None
    return [b["code"] for b in body["blocked"]]


def test_unknown_operation_is_blocked(app, client) -> None:
    assert blocked(app, client, {"operation": "run_sql", "query": "drop table x"}) == ["operation_not_allowed"]


def test_unknown_column_is_blocked(app, client) -> None:
    assert blocked(app, client, {"operation": "trim_whitespace", "columns": ["nope"]}) == ["not_executable"]


def test_bad_parameters_are_blocked(app, client) -> None:
    step = {"operation": "change_case", "columns": ["category"], "case": "sideways"}
    assert blocked(app, client, step) == ["invalid_parameters"]


def test_wrong_column_type_is_blocked(app, client) -> None:
    step = {"operation": "standardize_dates", "column": "quantity"}
    assert blocked(app, client, step) == ["wrong_column_type"]


def test_a_value_the_user_never_mentioned_is_blocked(app, client) -> None:
    step = {"operation": "handle_missing", "column": "category", "strategy": "fill", "fill_value": "Gadgets"}
    assert blocked(app, client, step, request="fill the empty categories") == ["invented_value"]


def test_a_value_the_user_typed_is_allowed(app, client) -> None:
    dataset = ready(client)
    step = {"operation": "handle_missing", "column": "category", "strategy": "fill", "fill_value": "Gadgets"}
    script(app, answer(step))
    assert ask(client, dataset, "fill empty categories with Gadgets").json()["status"] == "ok"


def test_removing_more_than_half_the_rows_is_blocked(app, client) -> None:
    step = {"operation": "remove_duplicates", "columns": ["category"]}
    assert blocked(app, client, step) == ["removes_too_much"]


def test_the_model_can_say_it_cannot_do_it(app, client) -> None:
    dataset = ready(client)
    script(app, answer(cannot_do="I cannot translate text."))
    body = ask(client, dataset, "translate to French").json()
    assert body["status"] == "no_plan"
    assert body["message"] == "I cannot translate text."


def test_provider_failure_is_reported_not_raised(app, client) -> None:
    dataset = ready(client)
    script(app, ProviderError("unavailable", "down"))
    response = ask(client, dataset)
    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"


def test_the_prompt_holds_the_request_but_not_the_rows(app, client) -> None:
    dataset = ready(client)
    provider = script(app, answer(DEDUPE))
    ask(client, dataset, "please tidy this up")
    sent = "\n".join(m.content for m in provider.calls[0].messages)
    assert "please tidy this up" in sent
    assert "R011" not in sent.split('<data name="table">')[1].split("</data>")[0]


def test_needs_a_report_first(client) -> None:
    assert ask(client, new_dataset(client)).status_code == 409


def test_another_user_cannot_plan(app, client) -> None:
    assert ask(client, ready(client), user=BOB).status_code == 404


def test_empty_and_huge_requests_are_refused(client) -> None:
    dataset = new_dataset(client)
    assert ask(client, dataset, "  ").status_code == 422
    assert ask(client, dataset, "x" * 1001).status_code == 422


def test_offline_demo_provider_answers_the_example_request(tmp_path) -> None:
    from app.llm import demo
    from app.llm.prompts import PLAN
    from app.llm.providers import CompletionRequest
    from app.services.planning import planning_operations

    table = {"columns": [{"name": "when", "type": "date"}]}
    messages = PLAN.render(
        table=table, request="remove duplicates and make all dates YYYY-MM-DD", operations=planning_operations()
    )
    steps = json.loads(demo.respond(CompletionRequest(messages=messages)))["steps"]
    assert steps == [
        {"operation": "remove_duplicates", "keep": "first"},
        {"operation": "standardize_dates", "column": "when", "input_format": "auto"},
    ]
