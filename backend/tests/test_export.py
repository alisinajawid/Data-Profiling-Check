"""A8: download a version as CSV or XLSX, safe against spreadsheet formulas."""

import io

import openpyxl
import pandas as pd

from app.services.export import to_csv, to_xlsx
from tests.test_cleaning_api import DEDUPE_KEY, app, apply, client, new_dataset  # noqa: F401
from tests.test_datasets import ALICE, BOB, auth

DANGEROUS = pd.DataFrame(
    {"=name": ["=1+1", "+cmd", "@SUM(A1)", "-2+3", "-5", "+3.5", "ok", None]}, dtype=object
)
SAFE = ["'=1+1", "'+cmd", "'@SUM(A1)", "'-2+3", "-5", "+3.5", "ok"]


def test_csv_escapes_formulas_but_keeps_numbers() -> None:
    lines = to_csv(DANGEROUS).decode("utf-8-sig").splitlines()
    assert lines[0] == "'=name"
    assert lines[1:8] == SAFE


def test_xlsx_cells_are_never_formulas() -> None:
    sheet = openpyxl.load_workbook(io.BytesIO(to_xlsx(DANGEROUS))).active
    cells = [row[0] for row in sheet.iter_rows()]
    assert [c.value for c in cells[:8]] == ["'=name", *SAFE]
    assert all(c.data_type != "f" for c in cells)


def test_xlsx_drops_characters_excel_cannot_store() -> None:
    frame = pd.DataFrame({"a": ["x\x00y"]}, dtype=object)
    sheet = openpyxl.load_workbook(io.BytesIO(to_xlsx(frame))).active
    assert sheet["A2"].value == "xy"


def export(client, dataset, user=ALICE, **params):
    return client.get(f"/api/datasets/{dataset}/export", params=params, headers=auth(user))


def test_download_the_current_or_an_older_version(client) -> None:
    dataset = new_dataset(client)
    assert apply(client, dataset, [DEDUPE_KEY], confirm=True).status_code == 201
    current = export(client, dataset)
    assert current.status_code == 200
    assert current.headers["content-type"].startswith("text/csv")
    assert 'filename="quality_records_v2.csv"' in current.headers["content-disposition"]
    original = export(client, dataset, version=1)
    assert len(original.content.splitlines()) > len(current.content.splitlines())


def test_download_as_excel(client) -> None:
    response = export(client, new_dataset(client), format="xlsx")
    assert response.status_code == 200
    assert openpyxl.load_workbook(io.BytesIO(response.content)).active.max_row > 1


def test_another_user_cannot_download(client) -> None:
    assert export(client, new_dataset(client), user=BOB).status_code == 404


def test_unknown_version_and_format_are_refused(client) -> None:
    dataset = new_dataset(client)
    assert export(client, dataset, version=9).status_code == 404
    assert export(client, dataset, format="pdf").status_code == 422
