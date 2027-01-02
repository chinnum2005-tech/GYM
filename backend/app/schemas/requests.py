from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import (
    MembershipRequestStatus,
    PaymentConfirmationStatus,
    PaymentLinkStatus,
    PaymentMethod,
    PaymentStatus,
    StaffInvitationStatus,
)


# ---------------------------------------------------------------------------
# Permissions & Staff Invitations
# ---------------------------------------------------------------------------
class PermissionItemResponse(BaseModel):
    key: str
    label: str
    description: str


class StaffPermissionsUpdateRequest(BaseModel):
    permission_keys: list[str] = Field(default_factory=list)


class StaffInvitationCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    designation: str = Field(default="Staff", min_length=2, max_length=100)
    permission_keys: list[str] = Field(default_factory=list)
    expires_hours: int = Field(default=48, ge=1, le=168)

    @field_validator("phone")
    @classmethod
    def clean_optional_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid mobile number (10-15 digits).")
        return digits


class StaffInvitationResponse(BaseModel):
    id: UUID
    email: str
    phone: str | None = None
    full_name: str
    designation: str
    permission_keys: list[str]
    status: StaffInvitationStatus
    invited_by_email: str | None = None
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime
    dev_invite_url: str | None = None


class InvitationVerifyResponse(BaseModel):
    valid: bool
    email: str
    full_name: str
    designation: str
    permission_keys: list[str]
    expires_at: datetime


class InvitationAcceptRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("phone")
    @classmethod
    def clean_accept_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid mobile number (10-15 digits).")
        return digits


# ---------------------------------------------------------------------------
# Membership Requests & Payment Links
# ---------------------------------------------------------------------------
class MembershipRequestCreate(BaseModel):
    plan_id: UUID
    coupon_code: str | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=500)


class MembershipRequestReject(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class MembershipRequestAssign(BaseModel):
    staff_id: UUID | None = None


class PaymentLinkCreateRequest(BaseModel):
    expires_hours: int = Field(default=72, ge=1, le=720)
    notes: str | None = Field(default=None, max_length=500)
    send_email: bool = True


class PaymentLinkResponse(BaseModel):
    id: UUID
    membership_request_id: UUID
    gateway_link_id: str | None = None
    payment_url: str
    amount: Decimal
    currency: str
    status: PaymentLinkStatus
    created_by_name: str | None = None
    sent_at: datetime | None = None
    expires_at: datetime | None = None
    cancelled_at: datetime | None = None
    notes: str | None = None
    created_at: datetime


class RequestPaymentSummary(BaseModel):
    id: UUID
    receipt_number: str
    amount: Decimal
    payment_method: PaymentMethod
    status: PaymentStatus
    confirmation_status: PaymentConfirmationStatus
    gateway_payment_id: str | None = None
    offline_reference: str | None = None
    verified_at: datetime | None = None
    confirmed_at: datetime | None = None
    confirmed_by_name: str | None = None
    paid_at: datetime | None = None
    created_at: datetime


class SendQrRequest(BaseModel):
    admin_notes: str | None = Field(default=None, max_length=1000)
    send_email: bool = True


class MarkUnderReviewRequest(BaseModel):
    admin_notes: str | None = Field(default=None, max_length=1000)


class ApprovePaymentRequest(BaseModel):
    payment_reference: str | None = Field(default=None, max_length=120)
    payment_method: PaymentMethod = PaymentMethod.UPI_QR
    admin_notes: str | None = Field(default=None, max_length=1000)
    verified_in_bank: bool = Field(
        default=False,
        description="Must be true to confirm the owner/staff verified the actual bank/UPI transaction.",
    )


class ConfirmRequestPaymentRequest(BaseModel):
    payment_id: UUID | None = None
    offline_reference: str | None = Field(default=None, max_length=150)
    payment_method: PaymentMethod | None = None
    internal_notes: str | None = Field(default=None, max_length=1000)
    verified_in_bank: bool = False


class RecordOfflineRequestPayment(BaseModel):
    payment_method: PaymentMethod
    offline_reference: str = Field(..., min_length=2, max_length=150)
    internal_notes: str | None = Field(default=None, max_length=1000)


class MembershipRequestResponse(BaseModel):
    id: UUID
    request_number: str
    customer_id: UUID
    customer_name: str
    customer_email: str
    customer_phone: str
    plan_id: UUID
    plan_name_snapshot: str
    duration_days_snapshot: int
    plan_price_snapshot: Decimal
    admission_fee_snapshot: Decimal = Decimal("0.00")
    discount_snapshot: Decimal
    tax_rate_snapshot: Decimal
    tax_amount_snapshot: Decimal
    final_amount: Decimal
    coupon_code_snapshot: str | None = None
    status: MembershipRequestStatus
    assigned_staff_id: UUID | None = None
    assigned_staff_name: str | None = None
    reviewed_by_name: str | None = None
    reviewed_at: datetime | None = None
    rejection_reason: str | None = None
    notes: str | None = None
    # Manual UPI QR fields
    qr_sent_at: datetime | None = None
    qr_sent_by_name: str | None = None
    has_qr_code: bool = False
    upi_id: str | None = None
    upi_payee_name: str | None = None
    upi_instructions: str | None = None
    payment_reference: str | None = None
    has_screenshot: bool = False
    proof_submitted_at: datetime | None = None
    proof_notes: str | None = None
    admin_notes: str | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    payments: list[RequestPaymentSummary] = Field(default_factory=list)
    activated_membership_number: str | None = None
    created_at: datetime
    updated_at: datetime


class CustomerAccessStatusResponse(BaseModel):
    access_stage: str
    has_active_membership: bool
    membership_status: str
    active_membership_number: str | None = None
    active_plan_name: str | None = None
    active_expiry: datetime | None = None
    latest_request: MembershipRequestResponse | None = None
    can_access_dashboard: bool
    can_submit_request: bool
