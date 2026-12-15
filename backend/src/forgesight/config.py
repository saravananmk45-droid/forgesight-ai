"""Validated environment configuration; secrets are never logged."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    # Neon CLI writes branch credentials to .env.local; retain .env support for
    # ordinary local settings and let the Neon file override supplied keys.
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", ".env.local", "../.env.local"), extra="ignore"
    )

    app_name: str = "ForgeSight AI"
    app_env: Literal["development", "production"] = "development"
    app_debug: bool = False
    app_api_key: SecretStr = Field(..., min_length=32)
    tenant_id: str = "local-development"
    database_url: str = "sqlite:///./storage/forgesight.db"
    storage_path: Path = Path("./storage")
    model_path: Path = Path("./storage/models/current.npz")
    auto_create_schema: bool = False
    auth_mode: Literal["local", "hybrid", "keycloak"] = "local"
    keycloak_issuer_url: str = ""
    keycloak_audience: str = "forgesight-frontend"
    keycloak_jwks_url: str = ""
    keycloak_client_id: str = "forgesight-frontend"
    keycloak_backend_client_id: str = "forgesight-backend"
    keycloak_client_secret: SecretStr | None = None
    keycloak_admin_base_url: str = ""
    keycloak_realm: str = "forgesight-prod"
    keycloak_admin_username: str = "admin"
    keycloak_admin_password: SecretStr | None = None
    keycloak_smtp_host: str = ""
    keycloak_smtp_port: int = Field(default=587, ge=1, le=65535)
    keycloak_smtp_user: str = ""
    keycloak_smtp_from: str = ""
    keycloak_smtp_password: SecretStr | None = None
    keycloak_smtp_use_tls: bool = True
    keycloak_jwks_cache_ttl_seconds: int = Field(default=300, ge=10, le=86400)
    auth_rate_limit_max_attempts: int = Field(default=10, ge=1, le=1000)
    auth_rate_limit_window_seconds: int = Field(default=300, ge=10, le=3600)
    max_image_bytes: int = Field(default=20_971_520, gt=0, le=52_428_800)
    max_video_bytes: int = Field(default=262_144_000, gt=0, le=524_288_000)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_mode: Literal["live", "mock"] = "mock"
    gemini_timeout_seconds: int = Field(default=15, ge=2, le=120)
    redis_url: str = "redis://127.0.0.1:6379/0"
    alert_cooldown_seconds: int = Field(default=60, ge=5, le=3600)
    alert_ack_timeout_seconds: int = Field(default=30, ge=5, le=600)
    smtp_host: str = ""
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: SecretStr | None = None
    smtp_from: str = "alerts@forgesight.local"
    smtp_use_tls: bool = False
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
        if self.app_env == "production" and self.auto_create_schema:
            raise ValueError(
                "AUTO_CREATE_SCHEMA must be false in production; run Alembic migrations"
            )
        if self.app_env == "production":
            try:
                database_url = make_url(self.database_url)
            except ArgumentError as exc:
                raise ValueError(
                    "Production DATABASE_URL must be a valid PostgreSQL SQLAlchemy URL"
                ) from exc
            if database_url.drivername not in {"postgresql", "postgresql+psycopg"}:
                raise ValueError("Production requires a PostgreSQL DATABASE_URL")
            if not database_url.host or not database_url.database:
                raise ValueError(
                    "Production PostgreSQL DATABASE_URL must include a host and database"
                )
            if str(database_url.query.get("sslmode", "")).lower() not in {
                "require",
                "verify-ca",
                "verify-full",
            }:
                raise ValueError("Production PostgreSQL DATABASE_URL must require TLS with sslmode")
            if not self.cors_origins:
                raise ValueError("Production requires at least one explicit HTTPS ALLOWED_ORIGINS")
            for origin in self.cors_origins:
                try:
                    parsed = urlsplit(origin)
                    valid_origin = (
                        parsed.scheme == "https"
                        and parsed.hostname is not None
                        and "*" not in parsed.hostname
                        and "\\" not in parsed.hostname
                        and "%" not in parsed.hostname
                        and "REPLACE_" not in origin
                        and not any(character.isspace() for character in origin)
                        and parsed.username is None
                        and parsed.password is None
                        and not parsed.path
                        and not parsed.query
                        and not parsed.fragment
                    )
                    _ = parsed.port
                except ValueError:
                    valid_origin = False
                if not valid_origin:
                    raise ValueError(
                        "Production ALLOWED_ORIGINS entries must be exact HTTPS origins "
                        "without paths, credentials, query strings, or wildcards"
                    )
        if self.auth_mode in {"hybrid", "keycloak"}:
            if not self.keycloak_issuer_url.strip() or not self.keycloak_client_id.strip():
                raise ValueError(
                    "KEYCLOAK_ISSUER_URL and KEYCLOAK_CLIENT_ID are required when "
                    "AUTH_MODE is hybrid or keycloak"
                )
            if self.app_env == "production":
                if not self.keycloak_issuer_url.strip().startswith("https://"):
                    raise ValueError("Production KEYCLOAK_ISSUER_URL must use HTTPS")
                if self.keycloak_jwks_url.strip() and not (
                    self.keycloak_jwks_url.strip().startswith("https://")
                ):
                    raise ValueError("Production KEYCLOAK_JWKS_URL must use HTTPS")
        return self

    @property
    def resolved_jwks_url(self) -> str:
        if self.keycloak_jwks_url.strip():
            return self.keycloak_jwks_url.strip()
        issuer = self.keycloak_issuer_url.strip().rstrip("/")
        return f"{issuer}/protocol/openid-connect/certs" if issuer else ""

    @property
    def accepted_audiences(self) -> list[str]:
        return [item.strip() for item in self.keycloak_audience.split(",") if item.strip()]

    @property
    def cors_origins(self) -> list[str]:
        origins: list[str] = []
        for raw in self.allowed_origins.split(","):
            origin = raw.strip()
            if not origin:
                continue
            if self.app_env == "development" and origin.startswith("//"):
                origin = f"http:{origin}"
            origins.append(origin)
        return origins


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]  # loaded from environment at startup
    except ValidationError as exc:
        names = sorted({str(error["loc"][0]).upper() for error in exc.errors()})
        raise RuntimeError(
            "ForgeSight configuration is invalid for: "
            + ", ".join(names)
            + ". Configure these values in .env or .env.local; see docs/Environment_Setup_Guide.md."
        ) from None
