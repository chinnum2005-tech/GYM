from datetime import datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.enums import (
    MembershipStatus,
    PaymentMethod,
    PaymentStatus,
    RefundStatus,
    RegistrationStatus,
    RegistrationType,
)


class RegistrationCreateRequest(BaseModel):
    plan_id: UUID
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, min_length=10, max_length=15)
    coupon_code: str | None = Field(default=None, max_length=50)
    registration_type: RegistrationType = RegistrationType.NEW

    @field_validator("phone")
    @classmethod
    def clean_reg_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid mobile number (10-15 digits).")
        return digits


class RegistrationDetailsUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, min_length=10, max_length=15)
    coupon_code: str | None = None
    clear_coupon: bool = False


class RegistrationResponse(BaseModel):
    id: UUID
    registration_number: str
    user_id: UUID
    plan_id: UUID
    registration_type: RegistrationType
    full_name: str
    email: str
    phone: str
    plan_name_snapshot: str
    duration_days_snapshot: int
    original_price: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    final_amount: Decimal
    coupon_code_snapshot: str | None = None
    status: RegistrationStatus
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class CreateOrderRequest(BaseModel):
    registration_id: UUID
    idempotency_key: str | None = Field(default=None, max_length=120)


class CreateOrderResponse(BaseModel):
    payment_id: UUID
    receipt_number: str
    razorpay_order_id: str
    razorpay_key_id: str
    amount_paise: int
    amount: Decimal
    currency: str
    customer_name: str
    customer_email: str
    customer_phone: str
    plan_name: str


class VerifyPaymentRequest(BaseModel):
    payment_id: UUID
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class OfflinePaymentRequest(BaseModel):
    registration_id: UUID
    payment_method: PaymentMethod
    notes: str | None = Field(default=None, max_length=500)


class ConfirmOfflinePaymentRequest(BaseModel):
    offline_reference: str = Field(..., min_length=2, max_length=150)
    internal_notes: str | None = Field(default=None, max_length=1000)


class RefundRequest(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0)
    reason: str = Field(..., min_length=3, max_length=500)


class PaymentResponse(BaseModel):
    id: UUID
    receipt_number: str
    registration_id: UUID | None = None
    registration_number: str | None = None
    user_id: UUID
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    membership_id: UUID | None = None
    plan_name: str | None = None
    amount: Decimal
    currency: str
    payment_method: PaymentMethod
    status: PaymentStatus
    gateway_order_id: str | None = None
    gateway_payment_id: str | None = None
    offline_reference: str | None = None
    internal_notes: str | None = None
    confirmed_by_name: str | None = None
    paid_at: datetime | None = None
    refund_amount: Decimal
    refund_status: RefundStatus
    refund_reason: str | None = None
    failure_reason: str | None = None
    instructions: str | None = None
    created_at: datetime
    updated_at: datetime


class MembershipHistoryItem(BaseModel):
    id: UUID
    previous_status: str | None = None
    new_status: str
    action: str
    note: str | None = None
    created_at: datetime


class MembershipResponse(BaseModel):
    id: UUID
    membership_number: str
    qr_code_token: str
    verification_url: str
    user_id: UUID
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    plan_id: UUID
    registration_id: UUID | None = None
    source_request_id: UUID | None = None
    plan_name_snapshot: str
    duration_days_snapshot: int
    price_paid: Decimal
    original_price_snapshot: Decimal
    discount_snapshot: Decimal
    start_date: datetime
    end_date: datetime
    remaining_days: int
    status: MembershipStatus
    suspended_reason: str | None = None
    cancelled_reason: str | None = None
    created_at: datetime
    history: list[MembershipHistoryItem] = Field(default_factory=list)


class MembershipActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class PublicMembershipVerification(BaseModel):
    valid: bool
    membership_number: str
    member_display_name: str
    plan_name: str
    status: MembershipStatus
    start_date: datetime
    end_date: datetime
    gym_name: str
