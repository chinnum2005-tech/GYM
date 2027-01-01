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
    totp_enabled: bool = False
    must_change_password: bool = False
    permissions: list[str] = Field(default_factory=list)
    has_active_membership: bool = False
    access_stage: str = "PUBLIC"
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int = 0
    user: UserSummary | None = None
    requires_2fa: bool = False
    enrollment_required: bool = False
    challenge_token: str | None = None
    requires_email_verification: bool = False
    verification_email: str | None = None
    verification_expires_in_seconds: int | None = None
    message: str | None = None
    dev_otp_hint: str | None = None


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class ResendVerificationOtpRequest(BaseModel):
    email: EmailStr


class OtpSendResponse(BaseModel):
    message: str
    expires_in_seconds: int
    dev_otp_hint: str | None = None


class TwoFactorEnrollRequest(BaseModel):
    challenge_token: str | None = None


class TwoFactorEnrollResponse(BaseModel):
    secret: str
    otpauth_uri: str
    issuer: str
    account_email: str


class TwoFactorEnableRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=12)
    challenge_token: str | None = None


class TwoFactorEnableResponse(BaseModel):
    message: str
    recovery_codes: list[str]
    auth: AuthTokenResponse | None = None


class TwoFactorVerifyRequest(BaseModel):
    challenge_token: str = Field(..., min_length=10)
    code: str = Field(..., min_length=6, max_length=16, description="6-digit TOTP or single-use recovery code")


class TwoFactorDisableRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    code: str = Field(..., min_length=6, max_length=16)


class TwoFactorRegenerateRecoveryRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    code: str = Field(..., min_length=6, max_length=16)


class PasswordResetLinkRequest(BaseModel):
    email: EmailStr


class PasswordResetLinkResponse(BaseModel):
    message: str
    dev_reset_token: str | None = None


class PasswordResetLinkConfirmRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class ContactChangeCreateRequest(BaseModel):
    contact_type: str = Field(..., pattern="^(email|phone)$")
    new_value: str = Field(..., min_length=5, max_length=255)
    current_password: str = Field(..., min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=16)


class ContactChangeCreateResponse(BaseModel):
    request_id: UUID
    message: str
    expires_in_seconds: int
    dev_code_hint: str | None = None


class ContactChangeConfirmRequest(BaseModel):
    request_id: UUID
    code: str = Field(..., min_length=6, max_length=8)


class SessionItemResponse(BaseModel):
    id: UUID
    user_agent: str | None = None
    ip_address: str | None = None
    created_at: datetime
    expires_at: datetime
    is_current: bool = False
