import json
from functools import lru_cache
from typing import Any, List
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-only-insecure-secret-key-please-override-in-env-64-chars-min"
INSECURE_DEFAULT_PASSWORDS = {
    "ChangeMe@Owner123!",
    "ChangeMe@Staff123!",
    "password",
    "admin123",
    "12345678",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "Apex Iron Gym"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    ENABLE_API_DOCS: bool = True
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = INSECURE_DEFAULT_SECRET
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    DATABASE_URL: str = "postgresql+psycopg2://gym_user:gym_pass@localhost:5432/gym_db"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, v: Any) -> Any:
        if isinstance(v, str):
            s = v.strip()
            if s.startswith("postgres://"):
                return "postgresql+psycopg2://" + s[len("postgres://"):]
            if s.startswith("postgresql://"):
                return "postgresql+psycopg2://" + s[len("postgresql://"):]
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> Any:
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return []
            if s.startswith("["):
                return json.loads(s)
            return [item.strip() for item in s.split(",") if item.strip()]
        return v

    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    OTP_EXPIRE_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 5
    OTP_DEV_LOG_ONLY: bool = True
    SMS_PROVIDER: str = "none"
    SMS_API_KEY: str = ""
    SMS_SENDER_ID: str = ""

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@apexiron.gym"
    SMTP_USE_TLS: bool = True

    SEED_OWNER_EMAIL: str = "owner@apexiron.gym"
    SEED_OWNER_PHONE: str = "9000000001"
    SEED_OWNER_PASSWORD: str = "ChangeMe@Owner123!"
    SEED_STAFF_EMAIL: str = "staff@apexiron.gym"
    SEED_STAFF_PHONE: str = "9000000002"
    SEED_STAFF_PASSWORD: str = "ChangeMe@Staff123!"

    @model_validator(mode="after")
    def enforce_production_security(self) -> "Settings":
        if self.ENVIRONMENT.lower() == "production":
            if (
                not self.SECRET_KEY
                or self.SECRET_KEY == INSECURE_DEFAULT_SECRET
                or "CHANGE_ME" in self.SECRET_KEY
                or len(self.SECRET_KEY) < 32
            ):
                raise ValueError(
                    "Production requires a strong SECRET_KEY (>= 32 chars, not a default value)."
                )
            if self.OTP_DEV_LOG_ONLY:
                raise ValueError("OTP_DEV_LOG_ONLY must be false in production.")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true in production (HTTPS required).")
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production.")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("SQLite is not supported in production. Use PostgreSQL.")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Wildcard CORS_ORIGINS ('*') is not permitted in production.")
        return self

    @property
    def razorpay_enabled(self) -> bool:
        return bool(self.RAZORPAY_KEY_ID.strip() and self.RAZORPAY_KEY_SECRET.strip())

    @property
    def razorpay_webhook_enabled(self) -> bool:
        return bool(self.RAZORPAY_WEBHOOK_SECRET.strip())

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.SMTP_HOST.strip() and self.SMTP_FROM_EMAIL.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
