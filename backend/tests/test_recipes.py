"""A8: save applied steps as a named recipe and replay it on a new upload."""

from tests.test_cleaning_api import DEDUPE_KEY, UPPER_CATEGORY, app, apply, client, new_dataset, preview  # noqa: F401
from tests.test_datasets import ALICE, BOB, auth


def cleaned(client) -> str:
    dataset = new_dataset(client)
    assert apply(client, dataset, [DEDUPE_KEY, UPPER_CATEGORY], confirm=True).status_code == 201
    return dataset


def save(client, dataset, name="Monthly clean", user=ALICE):
    return client.post("/api/recipes", json={"dataset_id": dataset, "name": name}, headers=auth(user))


def listed(client, user=ALICE):
    return client.get("/api/recipes", headers=auth(user)).json()


def test_saved_steps_replay_on_a_new_upload(client) -> None:
    response = save(client, cleaned(client))
    assert response.status_code == 201
    steps = response.json()["steps"]
    assert [s["operation"] for s in steps] == ["remove_duplicates", "change_case"]
    assert listed(client)[0]["name"] == "Monthly clean"
    again = preview(client, new_dataset(client), steps)
    assert again.status_code == 200 and again.json()["changes_anything"]


def test_a_dataset_without_steps_cannot_be_saved(client) -> None:
    assert save(client, new_dataset(client)).status_code == 422


def test_recipes_are_private(client) -> None:
    dataset = cleaned(client)
    recipe = save(client, dataset).json()["id"]
    assert save(client, dataset, user=BOB).status_code == 404
    assert listed(client, BOB) == []
    assert client.delete(f"/api/recipes/{recipe}", headers=auth(BOB)).status_code == 404
    assert client.delete(f"/api/recipes/{recipe}", headers=auth(ALICE)).status_code == 204
    assert listed(client) == []


def test_a_name_is_required(client) -> None:
    assert save(client, cleaned(client), name="  ").status_code == 422
