from datetime import datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import NotificationType, RenewalPolicy, UserRole


class GymSettingsPublic(BaseModel):
    gym_name: str
    tagline: str
    about_text: str
    logo_url: str | None = None
    address: str
    city: str
    phone: str
    email: str
    website_url: str | None = None
    operating_hours: dict
    google_maps_embed_url: str | None = None
    facilities: list[str]
    upi_instructions: str
    cash_instructions: str
    renewal_policy: RenewalPolicy
    tax_enabled: bool
    tax_name: str
    tax_rate: Decimal
    allow_coupon_stacking: bool
    currency_symbol: str
    upi_id: str | None = None
    upi_payee_name: str | None = None
    upi_qr_configured: bool = False
    upi_qr_updated_at: datetime | None = None
    sms_otp_enabled: bool = False


class GymSettingsUpdate(BaseModel):
    gym_name: str | None = Field(default=None, min_length=2, max_length=160)
    tagline: str | None = Field(default=None, max_length=255)
    about_text: str | None = None
    logo_url: str | None = None
    address: str | None = None
    city: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    website_url: str | None = None
    operating_hours: dict | None = None
    google_maps_embed_url: str | None = None
    facilities: list[str] | None = None
    upi_instructions: str | None = None
    cash_instructions: str | None = None
    upi_id: str | None = Field(default=None, max_length=120)
    upi_payee_name: str | None = Field(default=None, max_length=150)
    renewal_policy: RenewalPolicy | None = None
    tax_enabled: bool | None = None
    tax_name: str | None = Field(default=None, max_length=40)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=50)
    allow_coupon_stacking: bool | None = None
    currency_symbol: str | None = Field(default=None, max_length=8)

    @field_validator("google_maps_embed_url")
    @classmethod
    def validate_maps_embed(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        s = v.strip()
        allowed_prefixes = (
            "https://www.google.com/maps/",
            "https://maps.google.com/",
            "https://www.google.co.in/maps/",
        )
        if not s.startswith(allowed_prefixes):
            raise ValueError("Google Maps embed URL must be a valid https://www.google.com/maps/ URL.")
        return s

    @field_validator("website_url", "logo_url")
    @classmethod
    def validate_http_url(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        s = v.strip()
        if not (s.startswith("https://") or s.startswith("http://")):
            raise ValueError("URL must start with https:// or http://.")
        return s


class NotificationResponse(BaseModel):
    id: UUID
    user_id: UUID
    title: str
    message: str
    notification_type: NotificationType
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class SendNotificationRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    message: str = Field(..., min_length=3, max_length=2000)
    notification_type: NotificationType = NotificationType.ANNOUNCEMENT
    audience: str = Field(
        default="ALL_CUSTOMERS",
        description="ALL_CUSTOMERS, ACTIVE_MEMBERS, EXPIRING_SOON, or SPECIFIC_USERS",
    )
    user_ids: list[UUID] = Field(default_factory=list)
    expiring_within_days: int = Field(default=7, ge=1, le=90)


class StaffCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = UserRole.STAFF
    designation: str = Field(default="Front Desk Staff", max_length=100)


class StaffUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    designation: str | None = Field(default=None, max_length=100)
    role: UserRole | None = None
    is_active: bool | None = None


class StaffResponse(BaseModel):
    id: UUID
    email: str
    phone: str
    full_name: str
    designation: str
    role: UserRole
    is_active: bool
    permissions: list[str] = Field(default_factory=list)
    last_login_at: datetime | None = None
    created_at: datetime


class AuditLogResponse(BaseModel):
    id: UUID
    actor_email: str | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    previous_value: dict | None = None
    new_value: dict | None = None
    ip_address: str | None = None
    created_at: datetime
