from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    PROJECT_NAME: str = "Rifa Solidaria API"
    # Requiring an explicit environment prevents a production host from silently
    # inheriting development cookie and receipt-storage settings.
    ENVIRONMENT: Literal["development", "production"]
    DATABASE_URL: str
    SECRET_KEY: str
    RIFA_PROXY_SECRET: str | None = None
    ADMIN_SESSION_DAYS: int = 30
    ADMIN_SESSION_COOKIE: str = "rifa_admin_session"
    ADMIN_CSRF_COOKIE: str = "rifa_admin_csrf"
    ORDER_ACCESS_COOKIE: str = "rifa_order_access"
    ORDER_RECOVERY_GRACE_MINUTES: int = 1440
    PAYMENT_REVIEW_HOURS: int = 24

    ADMIN_EMAIL: str | None = None
    ADMIN_PASSWORD: str | None = None

    RAFFLE_ID: int = 1
    RAFFLE_DRAW_DATE: date = date(2026, 11, 12)
    RESERVATION_EXPIRE_MINUTES: int = 15
    RATE_LIMIT_ORDERS: int = 5
    RATE_LIMIT_WINDOW_SECONDS: int = 600
    CORS_ORIGINS: str = ""
    MAX_RECEIPT_SIZE_BYTES: int = 5 * 1024 * 1024
    RECEIPT_STORAGE_BACKEND: str = "local"
    RECEIPT_STORAGE_DIR: Path = BACKEND_ROOT / "storage" / "receipts"
    RECEIPT_S3_ENDPOINT_URL: str | None = None
    RECEIPT_S3_BUCKET: str | None = None
    RECEIPT_S3_REGION: str = "auto"
    RECEIPT_S3_ACCESS_KEY_ID: str | None = None
    RECEIPT_S3_SECRET_ACCESS_KEY: str | None = None

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError("SECRET_KEY must be a unique secret of at least 32 bytes")
        return value

    @field_validator(
        "ADMIN_SESSION_DAYS",
        "RESERVATION_EXPIRE_MINUTES",
        "RATE_LIMIT_ORDERS",
        "RATE_LIMIT_WINDOW_SECONDS",
        "ORDER_RECOVERY_GRACE_MINUTES",
        "PAYMENT_REVIEW_HOURS",
        "MAX_RECEIPT_SIZE_BYTES",
    )
    @classmethod
    def validate_positive_settings(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("This setting must be greater than zero")
        return value

    @model_validator(mode="after")
    def validate_production_database(self):
        if self.RECEIPT_STORAGE_BACKEND not in {"local", "s3"}:
            raise ValueError("RECEIPT_STORAGE_BACKEND must be 'local' or 's3'")
        if self.RECEIPT_STORAGE_BACKEND == "s3" and not all(
            (
                self.RECEIPT_S3_ENDPOINT_URL,
                self.RECEIPT_S3_BUCKET,
                self.RECEIPT_S3_ACCESS_KEY_ID,
                self.RECEIPT_S3_SECRET_ACCESS_KEY,
            )
        ):
            raise ValueError("S3 receipt storage requires endpoint, bucket, access key, and secret key")
        is_production = self.ENVIRONMENT.casefold() == "production"
        if is_production:
            if not self.RIFA_PROXY_SECRET:
                raise ValueError("Production requires RIFA_PROXY_SECRET")
            if len(self.RIFA_PROXY_SECRET.encode("utf-8")) < 32:
                raise ValueError("RIFA_PROXY_SECRET must be at least 32 bytes")
        if is_production and self.RECEIPT_STORAGE_BACKEND != "s3":
            raise ValueError("Production requires persistent S3-compatible receipt storage")
        if is_production:
            storage_endpoint = urlsplit(self.RECEIPT_S3_ENDPOINT_URL or "")
            if storage_endpoint.scheme != "https" or not storage_endpoint.hostname:
                raise ValueError("Production receipt storage requires an HTTPS endpoint")
            if not self.DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg2://")):
                raise ValueError("Production requires a PostgreSQL DATABASE_URL")
            weak_values = {
                "supersecretkey_please_change_in_production",
                "changeme",
                "change-me",
                "replace-me",
                "your-secret-key",
            }
            secret_value = self.SECRET_KEY.strip().casefold()
            if secret_value in weak_values or secret_value.startswith(("replace-", "change-", "your-", "example-")):
                raise ValueError("Production SECRET_KEY must be replaced with a generated secret")
        if "*" in self.CORS_ORIGINS:
            raise ValueError("CORS_ORIGINS must list explicit origins")
        if is_production:
            if not self.cors_origins:
                raise ValueError("Production requires explicit HTTPS CORS_ORIGINS")
            for origin in self.cors_origins:
                parsed_origin = urlsplit(origin)
                if (
                    parsed_origin.scheme != "https"
                    or not parsed_origin.hostname
                    or parsed_origin.hostname.casefold() in {"localhost", "127.0.0.1", "::1"}
                    or parsed_origin.path
                    or parsed_origin.query
                    or parsed_origin.fragment
                ):
                    raise ValueError("Production CORS_ORIGINS must contain HTTPS site origins only")
        return self

    @property
    def cors_origins(self) -> list[str]:
        origins = [origin.strip().rstrip("/") for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        if not origins and self.ENVIRONMENT.casefold() != "production":
            return ["http://localhost:5173", "http://127.0.0.1:5173"]
        return origins

settings = Settings()
