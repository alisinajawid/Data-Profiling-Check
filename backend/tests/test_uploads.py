"""Phase 3.5: automated checks for the main upload cases.

Every test also checks that no temporary file is left behind (Phase 3.4).
"""

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import create_app
from app.schemas import AnalysisReport, ErrorResponse
from tests.conftest import make_settings

URL = "/api/analyses"
CSV_TEXT = "record_id,category,quantity\nR001,repair,2\nR002,install,3\nR003,,1\n"


# ----------------------------------------------------------------- helpers


@pytest.fixture
def upload_tmp(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def client(upload_tmp: Path):
    settings = make_settings(
        upload_tmp_dir=upload_tmp,
        max_upload_mb=0.1,  # 100 KB keeps the "too large" tests fast
        max_xlsx_uncompressed_mb=1,
    )
    with TestClient(create_app(settings)) as test_client:  # `with` runs startup
        yield test_client
    # Phase 3.4: after every test, nothing may remain in the upload folder.
    assert list(upload_tmp.iterdir()) == []


def xlsx_bytes(rows: list[list], sheets: dict[str, list[list]] | None = None) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    for row in rows:
        sheet.append(row)
    for title, extra_rows in (sheets or {}).items():
        extra = workbook.create_sheet(title)
        for row in extra_rows:
            extra.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def post(client: TestClient, name: str, content: bytes, config: dict | str | None = None):
    data = {}
    if config is not None:
        data["config"] = config if isinstance(config, str) else json.dumps(config)
    return client.post(URL, files={"file": (name, content)}, data=data)


def assert_ok(response) -> AnalysisReport:
    assert response.status_code == 201, response.text
    return AnalysisReport.model_validate(response.json())


def assert_error(response, status: int, code: str) -> str:
    assert response.status_code == status, response.text
    error = ErrorResponse.model_validate(response.json()).error
    assert error.code == code
    assert error.request_id == response.headers["x-request-id"]
    return error.message


# ----------------------------------------------------------------- valid files


def test_valid_csv(client) -> None:
    report = assert_ok(post(client, "records.csv", CSV_TEXT.encode()))
    assert report.dataset.file_format == "csv"
    assert report.dataset.row_count == 3
    assert report.dataset.columns == ["record_id", "category", "quantity"]
    assert report.dataset.size_bytes == len(CSV_TEXT.encode())
    assert report.profile.row_count == 3


def test_semicolon_csv_with_bom(client) -> None:
    content = "﻿record_id;quantity\nR001;2\nR002;3\n".encode("utf-8")
    report = assert_ok(post(client, "excel-export.csv", content))
    assert report.dataset.columns == ["record_id", "quantity"]  # BOM removed, ";" detected


def test_cyrillic_windows_1251_csv(client) -> None:
    content = "город,количество\nБишкек,2\nОш,3\n".encode("cp1251")
    report = assert_ok(post(client, "cities.csv", content))
    assert report.dataset.columns == ["город", "количество"]


def test_valid_xlsx(client) -> None:
    content = xlsx_bytes([["record_id", "quantity"], ["R001", 2], ["R002", None]])
    report = assert_ok(post(client, "records.xlsx", content))
    assert report.dataset.file_format == "xlsx"
    assert report.dataset.sheet_name == "Data"
    assert report.dataset.row_count == 2


def test_csv_and_xlsx_give_the_same_shape(client) -> None:
    rows = [["record_id", "category", "quantity"], ["R001", "repair", 2], ["R002", "install", 3]]
    csv_text = "\n".join(",".join(str(v) for v in row) for row in rows) + "\n"
    from_csv = assert_ok(post(client, "a.csv", csv_text.encode())).dataset
    from_xlsx = assert_ok(post(client, "a.xlsx", xlsx_bytes(rows))).dataset
    assert (from_csv.row_count, from_csv.columns) == (from_xlsx.row_count, from_xlsx.columns)


def test_xlsx_named_sheet(client) -> None:
    content = xlsx_bytes([["a"], [1]], sheets={"Second": [["x", "y"], [1, 2], [3, 4]]})
    report = assert_ok(post(client, "book.xlsx", content, {"sheet_name": "Second"}))
    assert report.dataset.sheet_name == "Second"
    assert report.dataset.columns == ["x", "y"]


def test_config_is_echoed_in_report(client) -> None:
    config = {"record_id_column": "record_id", "required_columns": ["category"]}
    report = assert_ok(post(client, "records.csv", CSV_TEXT.encode(), config))
    assert report.config.required_columns == ["category"]


def test_file_name_is_cleaned(client) -> None:
    report = assert_ok(post(client, "../../etc/records.csv", CSV_TEXT.encode()))
    assert report.dataset.file_name == "records.csv"


def test_blank_trailing_rows_and_empty_columns_are_ignored(client) -> None:
    content = xlsx_bytes([["a", "b", None], [1, 2, None], [None, None, None], [3, 4, None]])
    report = assert_ok(post(client, "gaps.xlsx", content))
    assert report.dataset.columns == ["a", "b"]
    assert report.dataset.row_count == 3  # the empty row in the middle is kept


# ----------------------------------------------------------------- wrong type


@pytest.mark.parametrize("name", ["notes.txt", "data.json", "no_extension", "old.xls"])
def test_unsupported_extensions(client, name: str) -> None:
    assert_error(post(client, name, b"a,b\n1,2\n"), 415, "unsupported_file_type")


def test_xls_gets_a_helpful_message(client) -> None:
    message = assert_error(post(client, "old.xls", b"x"), 415, "unsupported_file_type")
    assert "save it as .xlsx" in message


def test_csv_renamed_to_xlsx(client) -> None:
    assert_error(post(client, "fake.xlsx", CSV_TEXT.encode()), 415, "unsupported_file_type")


def test_xlsx_renamed_to_csv(client) -> None:
    content = xlsx_bytes([["a"], [1]])
    assert_error(post(client, "renamed.csv", content), 415, "unsupported_file_type")


def test_binary_file_named_csv(client) -> None:
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(100)
    assert_error(post(client, "photo.csv", png), 415, "unsupported_file_type")


def test_zip_that_is_not_a_workbook(client) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<doc/>")
    assert_error(post(client, "letter.xlsx", buffer.getvalue()), 415, "unsupported_file_type")


# ----------------------------------------------------------------- empty


def test_zero_byte_file(client) -> None:
    assert_error(post(client, "empty.csv", b""), 400, "empty_file")


def test_header_only_csv(client) -> None:
    message = assert_error(post(client, "header.csv", b"a,b,c\n"), 400, "empty_file")
    assert "no data rows" in message


def test_blank_lines_only_csv(client) -> None:
    assert_error(post(client, "blank.csv", b"\n\n\n"), 400, "empty_file")


def test_empty_workbook(client) -> None:
    assert_error(post(client, "empty.xlsx", xlsx_bytes([])), 400, "empty_file")


# ----------------------------------------------------------------- malformed


def test_rows_with_too_many_fields(client) -> None:
    content = b"a,b\n1,2\n3,4,5,6\n"
    assert_error(post(client, "broken.csv", content), 422, "unreadable_file")


def test_damaged_xlsx(client) -> None:
    content = xlsx_bytes([["a"], [1]])
    damaged = content[: len(content) // 2]  # cut in half
    response = post(client, "damaged.xlsx", damaged)
    assert response.status_code in (415, 422)  # rejected cleanly either way
    ErrorResponse.model_validate(response.json())


def test_repeated_column_names(client) -> None:
    message = assert_error(post(client, "dup.csv", b"id,id\n1,2\n"), 422, "unreadable_file")
    assert "id" in message


def test_unknown_sheet(client) -> None:
    response = post(client, "book.xlsx", xlsx_bytes([["a"], [1]]), {"sheet_name": "Nope"})
    assert_error(response, 400, "invalid_config")
    assert response.json()["error"]["details"]["available_sheets"] == ["Data"]


# ----------------------------------------------------------------- size


def test_file_over_the_limit(client) -> None:
    content = b"a,b\n" + b"1,2\n" * 30_000  # ~120 KB > 100 KB limit
    assert_error(post(client, "big.csv", content), 413, "file_too_large")


def test_request_body_over_the_limit_is_rejected_early(client) -> None:
    content = b"a\n" + b"1\n" * 700_000  # 1.4 MB > limit + 1 MB allowance
    message = assert_error(post(client, "huge.csv", content), 413, "file_too_large")
    assert "0.1 MB" in message  # the file limit, not the internal request limit


def test_streamed_body_without_content_length(client) -> None:
    def body():
        yield b"--x\r\nContent-Disposition: form-data; name=\"file\"; filename=\"s.csv\"\r\n\r\n"
        for _ in range(20):
            yield b"1\n" * 100_000  # 4 MB in total, sent in chunks
        yield b"\r\n--x--\r\n"

    response = client.post(
        URL, content=body(), headers={"Content-Type": "multipart/form-data; boundary=x"}
    )
    assert_error(response, 413, "file_too_large")


def test_xlsx_zip_bomb(client) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", "0" * 3_000_000)  # 3 MB unpacked
    assert len(buffer.getvalue()) < 100_000  # but tiny when packed
    assert_error(post(client, "bomb.xlsx", buffer.getvalue()), 413, "file_too_large")


# ----------------------------------------------------------------- request problems


def test_missing_file_field(client) -> None:
    response = client.post(URL, data={"config": "{}"})
    assert_error(response, 422, "validation_error")


def test_config_not_json(client) -> None:
    assert_error(post(client, "a.csv", CSV_TEXT.encode(), "{not json"), 400, "invalid_config")


def test_config_breaks_the_rules(client) -> None:
    config = {"range_rules": [{"column": "quantity", "min": 10, "max": 1}]}
    response = post(client, "a.csv", CSV_TEXT.encode(), config)
    assert_error(response, 400, "invalid_config")
    assert response.json()["error"]["details"][0]["location"][0] == "range_rules"


# ----------------------------------------------------------------- temp files


def test_leftover_uploads_are_removed_at_startup(upload_tmp: Path) -> None:
    import os
    import time

    upload_tmp.mkdir(parents=True)
    old = upload_tmp / "old.csv"
    old.write_text("x")
    two_hours_ago = time.time() - 7200
    os.utime(old, (two_hours_ago, two_hours_ago))
    settings = make_settings(upload_tmp_dir=upload_tmp)
    with TestClient(create_app(settings)):
        pass
    assert not old.exists()


def test_temp_file_removed_after_crash(client, monkeypatch, upload_tmp: Path) -> None:
    def crash(*args, **kwargs):
        raise RuntimeError("parser crashed")

    monkeypatch.setattr("app.api.routes.analyses.read_upload", crash)
    assert_error(post(client, "a.csv", CSV_TEXT.encode()), 500, "internal_error")
    # the `client` fixture then asserts the upload folder is empty
