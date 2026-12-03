"""Information about the uploaded file itself (not its contents)."""

from enum import Enum

from pydantic import BaseModel, Field


class FileFormat(str, Enum):
    CSV = "csv"
    XLSX = "xlsx"


class DatasetInfo(BaseModel):
    file_name: str
    file_format: FileFormat
    size_bytes: int = Field(ge=0)
    sheet_name: str | None = None  # Excel only
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    columns: list[str]
