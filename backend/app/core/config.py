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

    APP_NAME: str = "MD Fitness"
    # Secure by default: an unset ENVIRONMENT gets production rules, never development shortcuts.
    ENVIRONMENT: str = "production"
    DEBUG: bool = False
    ENABLE_API_DOCS: bool = True
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = INSECURE_DEFAULT_SECRET
    JWT_ISSUER: str = "md-fitness-api"
    JWT_AUDIENCE: str = "md-fitness-clients"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    PASSWORD_RESET_EXPIRE_MINUTES: int = 30
    ENFORCE_OWNER_2FA: bool = True
    REQUIRE_STAFF_2FA: bool = False
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]
    FRONTEND_BASE_URL: str = "http://localhost:5173"
    APP_URL: str = ""  # Preferred canonical URL for email links; falls back to FRONTEND_BASE_URL

    DATABASE_URL: str = "postgresql+psycopg2://gym_user:gym_pass@localhost:5432/gym_db"
    REDIS_URL: str = ""
    DISTRIBUTED_RATE_LIMITING: bool = True
    # Number of reverse proxies in front of the API that append to X-Forwarded-For (0 = ignore header).
    TRUSTED_PROXY_COUNT: int = 0
    MAX_REQUEST_BODY_BYTES: int = 6 * 1024 * 1024
    MAX_EVENT_SUBSCRIBERS: int = 500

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

    OTP_EXPIRE_MINUTES: int = 10
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 60
    OTP_PER_ACCOUNT_MAX_PER_HOUR: int = 5
    OTP_PER_IP_MAX_PER_HOUR: int = 20
    OTP_ABUSE_BLOCK_MINUTES: int = 15
    OTP_DEV_LOG_ONLY: bool = True
    OTP_HMAC_SECRET: str = ""  # Dedicated secret for keyed HMAC-SHA256 OTP hashing; falls back to SECRET_KEY
    SMS_PROVIDER: str = "none"  # none | fast2sms | msg91 | twilio
    SMS_API_KEY: str = ""
    SMS_SENDER_ID: str = ""
    SMS_TEMPLATE_ID: str = ""  # MSG91 DLT template_id or Fast2SMS DLT message ID
    SMS_DEFAULT_COUNTRY_CODE: str = "91"
    FAST2SMS_ROUTE: str = "otp"  # otp | dlt
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_FROM_NUMBER: str = ""

    SMTP_HOST: str = ""
    SMTP_PORT: int = 2525
    # Preferred Brevo / standard env var names (with legacy fallback aliases below)
    SMTP_USER: str = ""
    SMTP_KEY: str = ""
    SENDER_EMAIL: str = ""
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@mdfitness.gym"
    SMTP_USE_TLS: bool = True

    # Neon Object Storage (S3-compatible private bucket) & dedicated file encryption key
    FILE_ENCRYPTION_KEY: str = ""  # Required in production (NO fallback to SECRET_KEY)
    AWS_ENDPOINT_URL_S3: str = ""
    AWS_REGION: str = "ap-southeast-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    NEON_BUCKET_NAME: str = ""
    SCREENSHOT_RETENTION_DAYS: int = 90

    SEED_OWNER_EMAIL: str = "owner@mdfitness.gym"
    SEED_OWNER_PHONE: str = "9000000001"
    SEED_OWNER_PASSWORD: str = "ChangeMe@Owner123!"
    SEED_STAFF_EMAIL: str = "staff@mdfitness.gym"
    SEED_STAFF_PHONE: str = "9000000002"
    SEED_STAFF_PASSWORD: str = "ChangeMe@Staff123!"
    # Production creates the sample staff account only when explicitly requested.
    SEED_CREATE_STAFF: bool = False

    @model_validator(mode="after")
    def enforce_production_security(self) -> "Settings":
        if self.is_production:
            if (
                not self.SECRET_KEY
                or self.SECRET_KEY == INSECURE_DEFAULT_SECRET
                or "CHANGE_ME" in self.SECRET_KEY
                or len(self.SECRET_KEY) < 32
            ):
                raise ValueError(
                    "Production requires a strong SECRET_KEY (>= 32 chars, not a default value)."
                )
            hmac_secret = self.OTP_HMAC_SECRET.strip()
            if hmac_secret and ("CHANGE_ME" in hmac_secret or len(hmac_secret) < 32):
                raise ValueError("OTP_HMAC_SECRET must be a random value of >= 32 chars when set.")
            if self.OTP_DEV_LOG_ONLY:
                raise ValueError("OTP_DEV_LOG_ONLY must be false in production.")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true in production (HTTPS required).")
            if self.COOKIE_SAMESITE.lower() == "none" and not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SAMESITE='none' requires COOKIE_SECURE=true.")
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production.")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("SQLite is not supported in production. Use PostgreSQL.")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Wildcard CORS_ORIGINS ('*') is not permitted in production.")
            if not self.ENFORCE_OWNER_2FA:
                raise ValueError("ENFORCE_OWNER_2FA must be true in production.")
            if not self.JWT_ISSUER.strip() or not self.JWT_AUDIENCE.strip():
                raise ValueError("JWT_ISSUER and JWT_AUDIENCE must be non-empty in production.")
            if self.SEED_OWNER_PASSWORD in INSECURE_DEFAULT_PASSWORDS or len(self.SEED_OWNER_PASSWORD) < 12:
                raise ValueError(
                    "Production requires a strong non-default SEED_OWNER_PASSWORD (>= 12 chars)."
                )
            if self.DISTRIBUTED_RATE_LIMITING:
                rurl = (self.REDIS_URL or "").strip()
                if not rurl or not (rurl.startswith("redis://") or rurl.startswith("rediss://")):
                    raise ValueError(
                        "Production with DISTRIBUTED_RATE_LIMITING=true requires a valid REDIS_URL (redis:// or rediss://)."
                    )
            sms_provider = (self.SMS_PROVIDER or "none").strip().lower()
            if sms_provider not in {"none", "fast2sms", "msg91", "twilio"}:
                raise ValueError("SMS_PROVIDER must be one of: none, fast2sms, msg91, twilio.")
            if sms_provider != "none":
                if not (self.SMS_API_KEY or "").strip():
                    raise ValueError(f"SMS_API_KEY is required when SMS_PROVIDER='{sms_provider}'.")
                if sms_provider == "msg91" and not (self.SMS_TEMPLATE_ID or "").strip():
                    raise ValueError("SMS_TEMPLATE_ID (DLT template ID) is required when SMS_PROVIDER='msg91'.")
                if sms_provider == "twilio":
                    if not (self.TWILIO_ACCOUNT_SID or "").strip():
                        raise ValueError("TWILIO_ACCOUNT_SID is required when SMS_PROVIDER='twilio'.")
                    if not ((self.TWILIO_FROM_NUMBER or "").strip() or (self.SMS_SENDER_ID or "").strip()):
                        raise ValueError("TWILIO_FROM_NUMBER (or SMS_SENDER_ID) is required when SMS_PROVIDER='twilio'.")
            # Strict production requirement: separate FILE_ENCRYPTION_KEY (NO fallback to SECRET_KEY)
            fek = (self.FILE_ENCRYPTION_KEY or "").strip()
            if not fek or "CHANGE_ME" in fek or len(fek) < 32:
                raise ValueError(
                    "Production requires a separate strong FILE_ENCRYPTION_KEY (Fernet key or >= 32 chars)."
                )
            if fek == self.SECRET_KEY.strip():
                raise ValueError("FILE_ENCRYPTION_KEY must be separate from SECRET_KEY in production.")
            # Strict production requirement: Neon Object Storage S3 credentials
            missing_s3 = [
                name
                for name, val in (
                    ("AWS_ENDPOINT_URL_S3", self.AWS_ENDPOINT_URL_S3),
                    ("AWS_ACCESS_KEY_ID", self.AWS_ACCESS_KEY_ID),
                    ("AWS_SECRET_ACCESS_KEY", self.AWS_SECRET_ACCESS_KEY),
                    ("NEON_BUCKET_NAME", self.NEON_BUCKET_NAME),
                )
                if not (val or "").strip()
            ]
            if missing_s3:
                raise ValueError(
                    f"Production requires Neon Object Storage settings: {', '.join(missing_s3)}."
                )
        return self

    @property
    def is_production(self) -> bool:
        """Anything that is not an explicit local environment is held to production rules."""
        return self.ENVIRONMENT.strip().lower() not in {"development", "dev", "testing", "test"}

    @property
    def app_base_url(self) -> str:
        return (self.APP_URL.strip() or self.FRONTEND_BASE_URL.strip() or "http://localhost:5173").rstrip("/")

    @property
    def effective_otp_hmac_secret(self) -> str:
        return self.OTP_HMAC_SECRET.strip() or self.SECRET_KEY

    @property
    def smtp_username(self) -> str:
        return self.SMTP_USER.strip() or self.SMTP_USERNAME.strip()

    @property
    def smtp_password(self) -> str:
        return self.SMTP_KEY.strip() or self.SMTP_PASSWORD.strip()

    @property
    def smtp_from_email(self) -> str:
        return self.SENDER_EMAIL.strip() or self.SMTP_FROM_EMAIL.strip()

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.SMTP_HOST.strip() and self.smtp_from_email)

    @property
    def sms_otp_enabled(self) -> bool:
        return bool(
            (self.SMS_PROVIDER or "none").strip().lower() != "none"
            and (self.SMS_API_KEY or "").strip()
        )

    @property
    def object_storage_enabled(self) -> bool:
        return bool(
            (self.AWS_ENDPOINT_URL_S3 or "").strip()
            and (self.AWS_ACCESS_KEY_ID or "").strip()
            and (self.AWS_SECRET_ACCESS_KEY or "").strip()
            and (self.NEON_BUCKET_NAME or "").strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
