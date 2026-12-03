"""Application settings.

Values come from (highest priority first):
1. real environment variables (how AWS / Vercel / Docker pass settings),
2. backend/.env (local development; never committed),
3. the defaults below.

Names are case-insensitive: MAX_UPLOAD_MB=10 in .env sets `max_upload_mb`.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",  # absolute, so it works from any working directory
        env_file_encoding="utf-8",
        extra="ignore",  # unrelated variables in the environment are not an error
    )

    # --- general ---
    app_name: str = "Data Quality Assessment API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api"

    # --- logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # "text" is easy to read in a terminal; "json" is easier to search on a server.
    log_format: Literal["text", "json"] = "text"

    # --- CORS: which frontend origins may call the API ---
    # In .env either a comma-separated list or a JSON list works:
    #   CORS_ORIGINS=http://localhost:3000,https://your-app.vercel.app
    # NoDecode stops pydantic-settings from forcing JSON; the validator below parses it.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # --- uploads (used from Phase 3) ---
    max_upload_mb: float = Field(default=10, gt=0, le=200)
    allowed_extensions: Annotated[list[str], NoDecode] = [".csv", ".xlsx"]
    max_evidence_items: int = Field(default=100, ge=1)  # cap per check in a report
    # An .xlsx file is a ZIP archive. A tiny file can expand to gigabytes when opened
    # (a "zip bomb"), so the total unpacked size is limited too.
    max_xlsx_uncompressed_mb: float = Field(default=100, gt=0)
    # Where uploads are stored while they are analysed. None = the system temp folder.
    upload_tmp_dir: Path | None = None

    # --- database (used from Phase 7). SecretStr keeps the password out of logs. ---
    database_url: SecretStr | None = None

    @field_validator("cors_origins", "allowed_extensions", mode="before")
    @classmethod
    def _parse_list(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _strip_trailing_slash(cls, origins: list[str]) -> list[str]:
        # Browsers send "https://x.vercel.app" without a slash; "…app/" would never match.
        return [origin.rstrip("/") for origin in origins]

    @field_validator("allowed_extensions")
    @classmethod
    def _normalise_extensions(cls, extensions: list[str]) -> list[str]:
        return [ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions]

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def max_request_bytes(self) -> int:
        # The whole request is a little larger than the file (form boundaries, config).
        return self.max_upload_bytes + 1024 * 1024

    @property
    def max_xlsx_uncompressed_bytes(self) -> int:
        return int(self.max_xlsx_uncompressed_mb * 1024 * 1024)


@lru_cache
def get_settings() -> Settings:
    """Read settings once and reuse them (call get_settings.cache_clear() in tests)."""
    return Settings()
