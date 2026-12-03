"""Safe handling of uploaded CSV and Excel files (Phase 3).

The steps, in order:
1. parse_config      – the optional rules JSON is valid            (400 invalid_config)
2. safe_display_name – the file name is cleaned for display only
3. detect_format     – the extension is .csv or .xlsx               (415 unsupported_file_type)
4. temporary_upload  – the file is copied to a private temp file in chunks,
                       stopping as soon as it is too large           (413 file_too_large)
                       and is ALWAYS deleted afterwards, even after an error
5. check_content     – the bytes really are text CSV / an Excel workbook
6. read_*            – the file is parsed into a pandas DataFrame    (422 unreadable_file)
7. apply_header      – the first row becomes the column names        (400 empty_file)

All cell values are read as text (dtype=str). Profiling (Phase 4) decides which
columns are numeric or dates. Reading everything as text keeps values such as "abc"
in a number column visible, so the validity checks can report them, and makes a CSV
and an Excel copy of the same data produce the same DataFrame.
"""

from __future__ import annotations

import csv
import json
import logging
import re
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

import pandas as pd
from openpyxl import load_workbook
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.schemas.analysis_config import AnalysisConfig
from app.schemas.dataset import DatasetInfo, FileFormat

logger = logging.getLogger("app.uploads")

CHUNK_SIZE = 1024 * 1024  # copy 1 MB at a time, never the whole file into memory
SNIFF_SIZE = 64 * 1024  # bytes inspected to check the content type
CSV_DELIMITERS = ",;\t|"  # Excel in Russian/European locales often saves with ";"
# Tried in order. UTF-8 (with or without BOM) first; Windows-1251 covers Cyrillic CSV
# files saved by older Excel versions.
CSV_ENCODINGS = ("utf-8-sig", "cp1251")
ZIP_SIGNATURE = b"PK\x03\x04"  # every .xlsx file starts with these bytes
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # old .xls or password-protected Excel
MAX_ZIP_ENTRIES = 10_000
STALE_UPLOAD_SECONDS = 60 * 60


@dataclass
class ParsedDataset:
    frame: pd.DataFrame
    info: DatasetInfo
    encoding: str | None = None  # CSV only
    delimiter: str | None = None  # CSV only


# ---------------------------------------------------------------- 1. config


def parse_config(raw: str | None) -> AnalysisConfig:
    """Turn the optional `config` form field (a JSON string) into AnalysisConfig."""
    if raw is None or not raw.strip():
        return AnalysisConfig()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AppError(
            ErrorCode.INVALID_CONFIG,
            "The analysis settings are not valid JSON.",
            details={"line": exc.lineno, "column": exc.colno, "problem": exc.msg},
        ) from exc
    try:
        return AnalysisConfig.model_validate(data)
    except ValidationError as exc:
        details = [
            {"location": [str(part) for part in err["loc"]], "message": err["msg"]}
            for err in exc.errors()
        ]
        raise AppError(
            ErrorCode.INVALID_CONFIG, "The analysis settings are invalid.", details=details
        ) from exc


# ---------------------------------------------------------------- 2–3. name and type


def safe_display_name(name: str | None) -> str:
    """The user's file name, cleaned. It is only shown in reports, never used as a path."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]  # drop "../../" etc.
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()  # drop control characters
    return base[:255] or "upload"


def detect_format(file_name: str, allowed_extensions: list[str]) -> FileFormat:
    extension = Path(file_name).suffix.lower()
    allowed = ", ".join(allowed_extensions)
    if extension == ".xls":
        raise AppError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "Old Excel files (.xls) are not supported. Open the file in Excel and save it as .xlsx.",
            details={"extension": extension, "allowed": allowed_extensions},
        )
    if extension not in allowed_extensions:
        shown = extension or "no extension"
        raise AppError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            f"Files with {shown} are not supported. Upload one of: {allowed}.",
            details={"extension": extension or None, "allowed": allowed_extensions},
        )
    return FileFormat(extension.lstrip("."))


# ---------------------------------------------------------------- 4. temporary storage


def upload_dir(settings: Settings) -> Path:
    directory = settings.upload_tmp_dir or Path(tempfile.gettempdir()) / "dq-uploads"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)  # readable by this user only
    return directory


@contextmanager
def temporary_upload(
    source: BinaryIO, *, suffix: str, directory: Path, max_bytes: int
) -> Iterator[tuple[Path, int]]:
    """Copy the upload to a new temp file and delete it when the `with` block ends.

    The file on disk gets a random name: the user's file name is never used as a
    path, so a name like "../../etc/passwd" cannot write anywhere else.
    """
    path = directory / f"{uuid4().hex}{suffix}"
    size = 0
    try:
        with path.open("xb") as target:  # "x" = fail rather than overwrite
            while chunk := source.read(CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise AppError(
                        ErrorCode.FILE_TOO_LARGE,
                        f"The file is larger than the {max_bytes / 1024 / 1024:g} MB limit.",
                        details={"max_bytes": max_bytes},
                    )
                target.write(chunk)
        yield path, size
    finally:
        # Runs after success, after an AppError, and after an unexpected crash.
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete temporary upload %s", path.name)


def purge_stale_uploads(directory: Path, max_age_seconds: int = STALE_UPLOAD_SECONDS) -> int:
    """Delete leftovers older than max_age (e.g. if the server was killed mid-request)."""
    removed = 0
    cutoff = time.time() - max_age_seconds
    for path in directory.glob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            logger.warning("Could not delete stale upload %s", path.name)
    return removed


# ---------------------------------------------------------------- 5. content checks


def check_content(path: Path, file_format: FileFormat, settings: Settings) -> None:
    """Make sure the bytes match the extension. Extensions are easy to fake."""
    with path.open("rb") as handle:
        head = handle.read(SNIFF_SIZE)

    if file_format is FileFormat.CSV:
        if head.startswith(ZIP_SIGNATURE) or head.startswith(OLE_SIGNATURE):
            raise AppError(
                ErrorCode.UNSUPPORTED_FILE_TYPE,
                "This file is an Excel workbook with a .csv name. Upload it as .xlsx, "
                "or save it from Excel as CSV.",
            )
        if b"\x00" in head:
            raise AppError(
                ErrorCode.UNSUPPORTED_FILE_TYPE,
                "This file is not a text CSV file (it contains binary data).",
            )
        return

    # .xlsx
    if head.startswith(OLE_SIGNATURE):
        raise AppError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "This is an old .xls file or a password-protected workbook. "
            "Save it as a normal .xlsx file without a password.",
        )
    if not head.startswith(ZIP_SIGNATURE):
        raise AppError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "The file has the .xlsx extension but is not an Excel workbook.",
        )
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            unpacked = sum(entry.file_size for entry in entries)
    except zipfile.BadZipFile as exc:
        raise AppError(
            ErrorCode.UNREADABLE_FILE, "The Excel file is damaged and cannot be opened."
        ) from exc
    if "xl/workbook.xml" not in names:
        raise AppError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "The file has the .xlsx extension but is not an Excel workbook.",
        )
    limit = settings.max_xlsx_uncompressed_bytes
    if len(entries) > MAX_ZIP_ENTRIES or unpacked > limit:
        raise AppError(
            ErrorCode.FILE_TOO_LARGE,
            f"The workbook is too large when unpacked ({unpacked / 1024 / 1024:.0f} MB; "
            f"the limit is {limit / 1024 / 1024:g} MB).",
            details={"unpacked_bytes": unpacked, "max_unpacked_bytes": limit},
        )


# ---------------------------------------------------------------- 6. parsing


def detect_encoding(path: Path) -> str:
    data = path.read_bytes()  # at most MAX_UPLOAD_MB
    for encoding in CSV_ENCODINGS:
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    raise AppError(
        ErrorCode.UNREADABLE_FILE,
        "The text encoding of this CSV file is not supported. Save it as 'CSV UTF-8'.",
    )


def detect_delimiter(path: Path, encoding: str) -> str:
    with path.open("r", encoding=encoding, newline="") as handle:
        sample = handle.read(SNIFF_SIZE)
    if "\n" in sample:
        sample = sample[: sample.rfind("\n")]  # ignore a half-read last line
    try:
        return csv.Sniffer().sniff(sample, delimiters=CSV_DELIMITERS).delimiter
    except csv.Error:
        return ","  # e.g. a single-column file


def read_csv(path: Path) -> tuple[pd.DataFrame, str, str]:
    encoding = detect_encoding(path)
    delimiter = detect_delimiter(path, encoding)
    try:
        raw = pd.read_csv(
            path,
            sep=delimiter,
            encoding=encoding,
            header=None,  # the header is applied in apply_header()
            dtype=str,
            keep_default_na=False,  # keep "NA", "null" etc. as text …
            na_values=[""],  # … only truly empty cells count as missing
            skip_blank_lines=True,
        )
    except pd.errors.EmptyDataError as exc:
        raise AppError(ErrorCode.EMPTY_FILE, "The file is empty.") from exc
    except pd.errors.ParserError as exc:
        raise AppError(
            ErrorCode.UNREADABLE_FILE,
            "The CSV file is malformed: some rows have a different number of columns.",
            details={"parser_message": str(exc).strip()},
        ) from exc
    return raw, encoding, delimiter


def read_xlsx(path: Path, sheet_name: str | None) -> tuple[pd.DataFrame, str]:
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet_names = list(workbook.sheetnames)
        workbook.close()
    except Exception as exc:  # openpyxl raises many different types for broken files
        raise AppError(
            ErrorCode.UNREADABLE_FILE, "The Excel file is damaged and cannot be opened."
        ) from exc

    if not sheet_names:
        raise AppError(ErrorCode.EMPTY_FILE, "The workbook has no sheets.")
    sheet = sheet_name or sheet_names[0]
    if sheet not in sheet_names:
        raise AppError(
            ErrorCode.INVALID_CONFIG,
            f"The sheet '{sheet}' was not found. Available sheets: {', '.join(sheet_names)}.",
            details={"available_sheets": sheet_names},
        )
    try:
        raw = pd.read_excel(path, sheet_name=sheet, header=None, dtype=str, engine="openpyxl")
    except Exception as exc:
        raise AppError(
            ErrorCode.UNREADABLE_FILE, f"The sheet '{sheet}' could not be read."
        ) from exc
    return raw, sheet


# ---------------------------------------------------------------- 7. header


def apply_header(raw: pd.DataFrame) -> pd.DataFrame:
    """Use the first row as column names and tidy formatting leftovers.

    - A column with a blank header AND no data is dropped (common in Excel).
    - A column with a blank header but some data is named column_<position>.
    - Repeated column names are an error: findings must point to one column.
    - Empty rows at the end are dropped; empty rows in between are kept, so
      row_number still matches the position in the file.
    """
    if raw.shape[0] == 0 or raw.shape[1] == 0:
        raise AppError(ErrorCode.EMPTY_FILE, "The file is empty.")

    header = ["" if pd.isna(value) else str(value).strip() for value in raw.iloc[0]]
    data = raw.iloc[1:]

    keep = [i for i, name in enumerate(header) if name or data.iloc[:, i].notna().any()]
    if not keep:
        raise AppError(ErrorCode.EMPTY_FILE, "The file has no column names and no data.")
    data = data.iloc[:, keep]
    names = [header[i] or f"column_{i + 1}" for i in keep]

    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise AppError(
            ErrorCode.UNREADABLE_FILE,
            f"Column names must be unique. Repeated: {', '.join(repeated)}.",
            details={"repeated_columns": repeated},
        )

    filled = data.notna().any(axis=1).to_numpy()
    if not filled.any():
        raise AppError(
            ErrorCode.EMPTY_FILE, "The file has a header row but no data rows."
        )
    last_filled = int(filled.nonzero()[0][-1])
    data = data.iloc[: last_filled + 1].reset_index(drop=True)
    data.columns = names
    return data


# ---------------------------------------------------------------- putting it together


def read_upload(
    path: Path,
    *,
    file_format: FileFormat,
    file_name: str,
    size_bytes: int,
    config: AnalysisConfig,
    settings: Settings,
) -> ParsedDataset:
    if size_bytes == 0:
        raise AppError(ErrorCode.EMPTY_FILE, "The file is empty (0 bytes).")
    check_content(path, file_format, settings)

    encoding = delimiter = sheet = None
    if file_format is FileFormat.CSV:
        raw, encoding, delimiter = read_csv(path)
    else:
        raw, sheet = read_xlsx(path, config.sheet_name)

    frame = apply_header(raw)
    info = DatasetInfo(
        file_name=file_name,
        file_format=file_format,
        size_bytes=size_bytes,
        sheet_name=sheet,
        row_count=len(frame),
        column_count=len(frame.columns),
        columns=[str(column) for column in frame.columns],
    )
    return ParsedDataset(frame=frame, info=info, encoding=encoding, delimiter=delimiter)
