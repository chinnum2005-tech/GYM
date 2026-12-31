from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import OtpPurpose, UserRole


class SendOtpRequest(BaseModel):
    target: str = Field(..., min_length=5, max_length=255)
    purpose: OtpPurpose = OtpPurpose.VERIFY_MOBILE


class VerifyOtpRequest(BaseModel):
    target: str = Field(..., min_length=5, max_length=255)
    code: str = Field(..., min_length=4, max_length=8)
    purpose: OtpPurpose = OtpPurpose.VERIFY_MOBILE


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, v: str) -> str:
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid mobile number (10-15 digits).")
        return digits


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=255, description="Email or mobile number")
    password: str = Field(..., min_length=1, max_length=128)
    portal: str | None = Field(default=None, description="Optional: 'customer' or 'admin'")


class PasswordResetConfirmRequest(BaseModel):
    target: str = Field(..., min_length=5, max_length=255)
    otp_code: str = Field(..., min_length=4, max_length=8)
    new_password: str = Field(..., min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class UserSummary(BaseModel):
    id: UUID
    email: EmailStr
    phone: str
    role: UserRole
    full_name: str
    designation: str | None = None
    is_active: bool
    is_mobile_verified: bool
    is_email_verified: bool
    profile_completed: bool = False
    permissions: list[str] = Field(default_factory=list)
    has_active_membership: bool = False
    access_stage: str = "PUBLIC"
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary


class OtpSendResponse(BaseModel):
    message: str
    expires_in_seconds: int
    dev_otp_hint: str | None = None
