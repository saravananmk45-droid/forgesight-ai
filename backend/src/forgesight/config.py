"""Validated environment configuration; secrets are never logged."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "ForgeSight AI"
    app_env: Literal["development", "production"] = "development"
    app_debug: bool = False
    app_api_key: SecretStr = Field(..., min_length=32)
    tenant_id: str = "local-development"
    database_url: str = "sqlite:///./storage/forgesight.db"
    storage_path: Path = Path("./storage")
    model_path: Path = Path("./storage/models/current.npz")
    max_image_bytes: int = Field(default=10_485_760, gt=0, le=52_428_800)
    allowed_origins: str = "http://localhost:5173"

    @field_validator("app_api_key")
    @classmethod
    def reject_placeholder_secret(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) < 32 or "REPLACE_" in raw or "LOAD_FROM_" in raw:
            raise ValueError(
                "APP_API_KEY must be a generated secret of at least 32 characters; "
                "see docs/Environment_Setup_Guide.md"
            )
        return value

    @field_validator("tenant_id")
    @classmethod
    def validate_tenant_id(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", value) is None:
            raise ValueError("TENANT_ID may contain only letters, numbers, underscore, and hyphen")
        return value

    @model_validator(mode="after")
    def reject_debug_in_production(self) -> "Settings":
        if self.app_env == "production" and self.app_debug:
            raise ValueError("APP_DEBUG must be false in production")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]  # loaded from environment at startup
    except ValidationError as exc:
        names = sorted({str(error["loc"][0]).upper() for error in exc.errors()})
        raise RuntimeError(
            "ForgeSight configuration is invalid for: "
            + ", ".join(names)
            + ". Configure these values in .env; see docs/Environment_Setup_Guide.md."
        ) from None
