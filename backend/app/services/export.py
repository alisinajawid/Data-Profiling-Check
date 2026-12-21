"""Download a stored version as CSV or XLSX (A8).

Spreadsheet programs run a cell that starts with = + - @ (or a tab / carriage return) as
a formula. Such text gets a leading apostrophe, so it stays text. Plain numbers like -5
are left alone.
"""

from __future__ import annotations

import csv
import io
import math

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _is_number(text: str) -> bool:
    try:
        return math.isfinite(float(text.replace(",", ".")))
    except ValueError:
        return False


def safe_cell(value: object) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    text = str(value)
    if text.startswith(FORMULA_STARTS) and not _is_number(text):
        return "'" + text
    return text


def _rows(frame: pd.DataFrame):
    yield [safe_cell(c) for c in frame.columns]
    for record in frame.itertuples(index=False, name=None):
        yield [safe_cell(v) for v in record]


def to_csv(frame: pd.DataFrame) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(_rows(frame))
    return out.getvalue().encode("utf-8-sig")  # the mark makes Excel read UTF-8 correctly


def to_xlsx(frame: pd.DataFrame) -> bytes:
    book = Workbook(write_only=True)
    sheet = book.create_sheet("data")
    for row in _rows(frame):
        sheet.append([ILLEGAL_CHARACTERS_RE.sub("", value) for value in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
