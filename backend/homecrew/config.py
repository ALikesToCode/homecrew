"""Application settings, read from environment variables (and a local .env in development)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    database_url: str = "postgresql+psycopg://homecrew:homecrew@localhost:5432/homecrew"
    redis_url: str | None = None

    jwt_secret: SecretStr
    jwt_ttl_minutes: int = Field(default=60, ge=5, le=24 * 60)

    # Comma-separated list of origins allowed to call the API from a browser.
    cors_origins: Annotated[list[str], NoDecode] = []
    # Where the single-page app is served; used to build payment return URLs.
    frontend_url: str = "http://localhost:5173"

    upload_dir: Path = Path("var/uploads")
    export_dir: Path = Path("var/exports")
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)

    auth_rate_limit: str = "10/minute"
    rate_limit_storage_uri: str = "memory://"

    payment_provider: Literal["fake", "stripe"] = "fake"
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    currency: str = "INR"

    # Availability windows are entered in this time zone.
    timezone: str = "Asia/Kolkata"
    slot_step_minutes: int = Field(default=30, ge=5, le=240)
    booking_lead_minutes: int = Field(default=60, ge=0)
    booking_horizon_days: int = Field(default=30, ge=1, le=365)

    reminder_lead_hours: int = Field(default=24, ge=1)
    reminder_interval_seconds: int = Field(default=600, ge=10)
    celery_task_always_eager: bool = False

    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_production(self) -> Settings:
        if self.environment == "production":
            if len(self.jwt_secret.get_secret_value()) < 32:
                raise ValueError("JWT_SECRET must be at least 32 characters in production")
            if self.payment_provider == "fake":
                raise ValueError("PAYMENT_PROVIDER=fake is not allowed in production")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must list explicit origins in production")
        if self.payment_provider == "stripe" and not (
            self.stripe_secret_key and self.stripe_webhook_secret
        ):
            raise ValueError(
                "PAYMENT_PROVIDER=stripe needs STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
