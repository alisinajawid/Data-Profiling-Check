"""Application settings.

Values come from (highest priority first):
1. real environment variables (how AWS / Vercel / Docker pass settings),
2. backend/.env (local development; never committed),
3. the defaults below.

Names are case-insensitive: MAX_UPLOAD_MB=10 in .env sets `max_upload_mb`.
"""

import json
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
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

    # --- database (A1). SecretStr keeps the password out of logs. ---
    # Supabase: Project Settings -> Database -> "Session pooler" connection string.
    # Empty outside production = a local SQLite file (backend/dev.db), so the app runs
    # with no setup; the tables are then created automatically.
    database_url: SecretStr | None = None

    # --- dataset sessions (A1): working copies of uploaded data, deleted on expiry ---
    dataset_storage_dir: Path | None = None  # None = <system temp>/dq-datasets
    dataset_ttl_hours: float = Field(default=24, gt=0)
    cleanup_interval_minutes: float = Field(default=15, gt=0)

    # --- sign-in (A1) ---
    # "dev": no sign-in, every request belongs to one local dev user (never in production).
    # "supabase": every request needs a Supabase access token (Authorization: Bearer ...).
    auth_mode: Literal["dev", "supabase"] = "dev"
    # Supabase -> Project Settings -> API. With supabase_url the token is checked against
    # the project's public signing keys (JWKS); supabase_jwt_secret is for projects that
    # still use the legacy shared secret.
    supabase_url: str | None = None
    supabase_jwt_secret: SecretStr | None = None
    dev_user_id: UUID = UUID("00000000-0000-0000-0000-00000000de00")

    # --- AI providers (A4) ---
    # Order = preference: the first provider that answers wins, the others are fallbacks.
    # Empty = AI off; the product still works with the rule-based suggestions.
    # Known names: groq, gemini, openrouter, ollama (and "fake" for offline development).
    llm_chain: Annotated[list[str], NoDecode] = []
    # Free tiers change limits and models often: check the model names in each provider's
    # dashboard and override them here instead of changing code.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    ollama_base_url: str = "http://localhost:11434/v1"  # a model running on your own computer
    ollama_model: str = "llama3.1"
    llm_timeout_s: float = Field(default=30, gt=0)
    llm_max_attempts: int = Field(default=2, ge=1, le=5)  # per provider, before moving on
    llm_cooldown_s: float = Field(default=60, ge=0)  # a failed provider rests this long
    llm_max_tokens: int = Field(default=1024, ge=64)
    # AI requests (suggestions, plans, rules, questions) per user per 24 hours; 0 = no limit (A9)
    ai_daily_limit: int = Field(default=50, ge=0)

    @field_validator("cors_origins", "allowed_extensions", "llm_chain", mode="before")
    @classmethod
    def _parse_list(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("llm_chain")
    @classmethod
    def _known_providers(cls, names: list[str]) -> list[str]:
        known = {"groq", "gemini", "openrouter", "ollama", "fake"}
        names = [name.strip().lower() for name in names]
        unknown = [name for name in names if name not in known]
        if unknown:
            raise ValueError(f"LLM_CHAIN has unknown provider(s) {unknown}; use {sorted(known)}")
        return names

    @field_validator("cors_origins")
    @classmethod
    def _strip_trailing_slash(cls, origins: list[str]) -> list[str]:
        # Browsers send "https://x.vercel.app" without a slash; "…app/" would never match.
        return [origin.rstrip("/") for origin in origins]

    @field_validator("allowed_extensions")
    @classmethod
    def _normalise_extensions(cls, extensions: list[str]) -> list[str]:
        return [ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions]

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.auth_mode == "supabase" and not (self.supabase_url or self.supabase_jwt_secret):
            raise ValueError("AUTH_MODE=supabase needs SUPABASE_URL or SUPABASE_JWT_SECRET")
        if self.environment == "production":
            if self.auth_mode != "supabase":
                raise ValueError("production requires AUTH_MODE=supabase")
            if self.database_url is None:
                raise ValueError("production requires DATABASE_URL")
            if "fake" in self.llm_chain:
                raise ValueError("the fake AI provider is for development and tests only")
        return self

    @property
    def sqlalchemy_url(self) -> str:
        """The database URL in the form SQLAlchemy expects (psycopg 3 driver for Postgres)."""
        if self.database_url is None:
            return f"sqlite:///{BACKEND_DIR / 'dev.db'}"
        url = self.database_url.get_secret_value()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def dataset_storage_path(self) -> Path:
        return self.dataset_storage_dir or Path(tempfile.gettempdir()) / "dq-datasets"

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
