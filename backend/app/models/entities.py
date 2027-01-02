from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    DiscountType,
    MembershipRequestStatus,
    MembershipStatus,
    NotificationType,
    OtpPurpose,
    PaymentConfirmationStatus,
    PaymentLinkStatus,
    PaymentMethod,
    PaymentStatus,
    RefundStatus,
    RegistrationStatus,
    RegistrationType,
    RenewalPolicy,
    StaffInvitationStatus,
    UserRole,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


# 1. users
class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_single_owner",
            "role",
            unique=True,
            postgresql_where=text("role = 'OWNER'"),
            sqlite_where=text("role = 'OWNER'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role", native_enum=False),
        default=UserRole.CUSTOMER,
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_mobile_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Security hardening: instant JWT invalidation, brute-force lockout, mandatory Owner 2FA
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    totp_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    totp_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Highest TOTP time-step already accepted (replay protection)
    totp_last_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)

    customer_profile: Mapped["CustomerProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    admin_profile: Mapped["AdminProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


# 2. customer_profiles
class CustomerProfile(Base, TimestampMixin):
    __tablename__ = "customer_profiles"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(30), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fitness_goal: Mapped[str | None] = mapped_column(String(255), nullable=True)
    profile_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped[User] = relationship(back_populates="customer_profile")


# 3. admin_profiles
class AdminProfile(Base, TimestampMixin):
    __tablename__ = "admin_profiles"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    designation: Mapped[str] = mapped_column(String(100), default="Staff", nullable=False)
    permissions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    user: Mapped[User] = relationship(back_populates="admin_profile")


# 4. membership_plans
class MembershipPlan(Base, TimestampMixin):
    __tablename__ = "membership_plans"
    __table_args__ = (
        CheckConstraint("duration_days > 0", name="ck_plan_duration_positive"),
        CheckConstraint("original_price >= 0", name="ck_plan_original_price_nonneg"),
        CheckConstraint("admission_fee >= 0", name="ck_plan_admission_fee_nonneg"),
        Index("ix_plans_active_archived", "is_active", "is_archived"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(60), default="GENERAL", nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    original_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # Optional direct plan-level offer price (null means no direct plan offer)
    offer_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # Optional one-time admission fee added to the payable total
    admission_fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    facilities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# 9. coupons (declared before registrations so FK resolves cleanly)
class Coupon(Base, TimestampMixin):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("discount_value >= 0", name="ck_coupon_value_nonneg"),
        CheckConstraint("min_purchase_amount >= 0", name="ck_coupon_min_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    code: Mapped[str | None] = mapped_column(String(50), unique=True, nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    discount_type: Mapped[DiscountType] = mapped_column(
        SAEnum(DiscountType, name="discount_type", native_enum=False), nullable=False
    )
    discount_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # Empty list means applicable to all active plans
    applicable_plan_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_customer_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    min_purchase_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    allow_stacking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_auto_apply: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


# 5. registrations
class Registration(Base, TimestampMixin):
    __tablename__ = "registrations"
    __table_args__ = (
        CheckConstraint("final_amount >= 0", name="ck_reg_final_amount_nonneg"),
        Index("ix_registrations_user_status", "user_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    registration_number: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("membership_plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    registration_type: Mapped[RegistrationType] = mapped_column(
        SAEnum(RegistrationType, name="registration_type", native_enum=False),
        default=RegistrationType.NEW,
        nullable=False,
    )
    # Customer contact snapshot at registration time
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)

    # Immutable price snapshot
    plan_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    duration_days_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    original_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    admission_fee_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    final_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    coupon_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("coupons.id", ondelete="SET NULL"), nullable=True
    )
    coupon_code_snapshot: Mapped[str | None] = mapped_column(String(50), nullable=True)

    status: Mapped[RegistrationStatus] = mapped_column(
        SAEnum(RegistrationStatus, name="registration_status", native_enum=False),
        default=RegistrationStatus.DRAFT,
        nullable=False,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship()
    plan: Mapped[MembershipPlan] = relationship()
    coupon: Mapped[Coupon | None] = relationship()
    membership: Mapped["Membership | None"] = relationship(
        back_populates="registration", uselist=False
    )
    payments: Mapped[list["Payment"]] = relationship(back_populates="registration")


# 6. memberships
class Membership(Base, TimestampMixin):
    __tablename__ = "memberships"
    __table_args__ = (
        Index("ix_memberships_user_status", "user_id", "status"),
        Index("ix_memberships_expiry", "end_date", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    membership_number: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    # Opaque token embedded in QR code (never exposes PII)
    qr_code_token: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("membership_plans.id", ondelete="RESTRICT"), nullable=False
    )
    # Unique registration_id guarantees no duplicate memberships per legacy registration
    registration_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("registrations.id", ondelete="RESTRICT"),
        unique=True,
        nullable=True,
    )
    # Unique source_request_id guarantees no duplicate memberships per membership request
    source_request_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("membership_requests.id", ondelete="RESTRICT"),
        unique=True,
        nullable=True,
    )
    activated_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    plan_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    duration_days_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    price_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    original_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )

    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[MembershipStatus] = mapped_column(
        SAEnum(MembershipStatus, name="membership_status", native_enum=False),
        default=MembershipStatus.ACTIVE,
        nullable=False,
        index=True,
    )
    suspended_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    activated_by: Mapped[User | None] = relationship(foreign_keys=[activated_by_id])
    plan: Mapped[MembershipPlan] = relationship()
    registration: Mapped["Registration | None"] = relationship(back_populates="membership")
    source_request: Mapped["MembershipRequest | None"] = relationship(
        foreign_keys=[source_request_id], back_populates="membership"
    )
    history: Mapped[list["MembershipHistory"]] = relationship(
        back_populates="membership", order_by="desc(MembershipHistory.created_at)"
    )


# 7. payments
class Payment(Base, TimestampMixin):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_payment_amount_nonneg"),
        Index("ix_payments_status_method", "status", "payment_method"),
        Index("ix_payments_created", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    receipt_number: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    registration_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("registrations.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    membership_request_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("membership_requests.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    payment_link_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("payment_links.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    membership_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("memberships.id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        SAEnum(PaymentMethod, name="payment_method", native_enum=False), nullable=False
    )
    status: Mapped[PaymentStatus] = mapped_column(
        SAEnum(PaymentStatus, name="payment_status", native_enum=False),
        default=PaymentStatus.CREATED,
        nullable=False,
        index=True,
    )
    gateway_order_id: Mapped[str | None] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    gateway_payment_id: Mapped[str | None] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    offline_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    internal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmation_status: Mapped[PaymentConfirmationStatus] = mapped_column(
        SAEnum(PaymentConfirmationStatus, name="payment_confirmation_status", native_enum=False),
        default=PaymentConfirmationStatus.NONE,
        nullable=False,
        index=True,
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    refund_status: Mapped[RefundStatus] = mapped_column(
        SAEnum(RefundStatus, name="refund_status", native_enum=False),
        default=RefundStatus.NONE,
        nullable=False,
    )
    refund_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    gateway_refund_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    registration: Mapped["Registration | None"] = relationship(back_populates="payments")
    membership_request: Mapped["MembershipRequest | None"] = relationship(
        foreign_keys=[membership_request_id], back_populates="payments"
    )
    payment_link: Mapped["PaymentLink | None"] = relationship(foreign_keys=[payment_link_id])
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    confirmed_by: Mapped[User | None] = relationship(foreign_keys=[confirmed_by_id])
    transactions: Mapped[list["PaymentTransaction"]] = relationship(
        back_populates="payment", order_by="desc(PaymentTransaction.created_at)"
    )


# 8. payment_transactions
class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    payment_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    gateway_event_id: Mapped[str | None] = mapped_column(
        String(150), unique=True, nullable=True, index=True
    )
    gateway_payment_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    payment: Mapped[Payment] = relationship(back_populates="transactions")


# 10. coupon_redemptions
class CouponRedemption(Base):
    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        UniqueConstraint("registration_id", name="uq_coupon_redemption_registration"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    coupon_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("coupons.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # NULL for redemptions that come from a UPI payment request rather than a registration
    registration_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("registrations.id", ondelete="RESTRICT"), nullable=True
    )
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    redeemed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 11. notifications
class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "is_read"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    notification_type: Mapped[NotificationType] = mapped_column(
        SAEnum(NotificationType, name="notification_type", native_enum=False),
        default=NotificationType.SYSTEM,
        nullable=False,
    )
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 12. membership_history
class MembershipHistory(Base):
    __tablename__ = "membership_history"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    membership_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("memberships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    performed_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    membership: Mapped[Membership] = relationship(back_populates="history")


# 13. gym_settings (singleton row for single gym)
class GymSettings(Base, TimestampMixin):
    __tablename__ = "gym_settings"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    gym_name: Mapped[str] = mapped_column(String(160), default="MD Fitness", nullable=False)
    tagline: Mapped[str] = mapped_column(
        String(255), default="Train Hard. Live Strong.", nullable=False
    )
    about_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    city: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    website_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    operating_hours: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    google_maps_embed_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    facilities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    upi_instructions: Mapped[str] = mapped_column(
        Text, default="Scan the MD Fitness UPI QR code, pay the exact amount, and upload your screenshot or UTR reference.", nullable=False
    )
    cash_instructions: Mapped[str] = mapped_column(
        Text, default="Visit the gym reception with your request number to pay in cash.", nullable=False
    )
    upi_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    upi_payee_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    upi_qr_image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    upi_qr_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    renewal_policy: Mapped[RenewalPolicy] = mapped_column(
        SAEnum(RenewalPolicy, name="renewal_policy", native_enum=False),
        default=RenewalPolicy.STACK_AFTER_EXPIRY,
        nullable=False,
    )
    tax_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tax_name: Mapped[str] = mapped_column(String(40), default="GST", nullable=False)
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    allow_coupon_stacking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    currency_symbol: Mapped[str] = mapped_column(String(8), default="₹", nullable=False)


# 14. audit_logs
class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    actor_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    previous_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False, index=True
    )


# 15. refresh_tokens
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    family_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 16. otp_codes (hashed OTPs for mobile verification & password recovery)
class OtpCode(Base):
    __tablename__ = "otp_codes"
    __table_args__ = (Index("ix_otp_target_purpose", "target", "purpose"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    target: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[OtpPurpose] = mapped_column(
        SAEnum(OtpPurpose, name="otp_purpose", native_enum=False), nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 17. roles
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 18. permissions
class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    permission_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 19. staff_permissions
class StaffPermission(Base):
    __tablename__ = "staff_permissions"
    __table_args__ = (
        UniqueConstraint("staff_id", "permission_id", name="uq_staff_permission"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    staff_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    granted_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    permission: Mapped[Permission] = relationship()
    staff: Mapped[User] = relationship(foreign_keys=[staff_id])


# 20. staff_invitations
class StaffInvitation(Base, TimestampMixin):
    __tablename__ = "staff_invitations"
    __table_args__ = (Index("ix_staff_invitations_email_status", "email", "status"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    designation: Mapped[str] = mapped_column(String(100), default="Staff", nullable=False)
    permission_keys: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    invitation_token_hash: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invited_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[StaffInvitationStatus] = mapped_column(
        SAEnum(StaffInvitationStatus, name="staff_invitation_status", native_enum=False),
        default=StaffInvitationStatus.PENDING,
        nullable=False,
        index=True,
    )

    invited_by: Mapped[User | None] = relationship(foreign_keys=[invited_by_id])


# 21. membership_requests
class MembershipRequest(Base, TimestampMixin):
    __tablename__ = "membership_requests"
    __table_args__ = (
        CheckConstraint("final_amount >= 0", name="ck_mreq_final_amount_nonneg"),
        Index("ix_mreq_customer_status", "customer_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    request_number: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    customer_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("membership_plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Immutable snapshots captured at submission time
    plan_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    duration_days_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    admission_fee_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    discount_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    tax_rate_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    tax_amount_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    final_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    coupon_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("coupons.id", ondelete="SET NULL"), nullable=True
    )
    coupon_code_snapshot: Mapped[str | None] = mapped_column(String(50), nullable=True)

    status: Mapped[MembershipRequestStatus] = mapped_column(
        SAEnum(MembershipRequestStatus, name="membership_request_status", native_enum=False),
        default=MembershipRequestStatus.REQUESTED,
        nullable=False,
        index=True,
    )
    assigned_staff_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Manual UPI QR payment workflow fields
    qr_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    qr_sent_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    qr_snapshot_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    upi_id_snapshot: Mapped[str | None] = mapped_column(String(120), nullable=True)
    upi_payee_snapshot: Mapped[str | None] = mapped_column(String(150), nullable=True)
    payment_reference: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    screenshot_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    screenshot_mime: Mapped[str | None] = mapped_column(String(60), nullable=True)
    proof_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proof_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    customer: Mapped[User] = relationship(foreign_keys=[customer_id])
    plan: Mapped[MembershipPlan] = relationship()
    coupon: Mapped[Coupon | None] = relationship()
    assigned_staff: Mapped[User | None] = relationship(foreign_keys=[assigned_staff_id])
    reviewed_by: Mapped[User | None] = relationship(foreign_keys=[reviewed_by_id])
    qr_sent_by: Mapped[User | None] = relationship(foreign_keys=[qr_sent_by_id])
    approved_by: Mapped[User | None] = relationship(foreign_keys=[approved_by_id])
    payment_links: Mapped[list["PaymentLink"]] = relationship(
        back_populates="membership_request", order_by="desc(PaymentLink.created_at)"
    )
    payments: Mapped[list["Payment"]] = relationship(
        foreign_keys="Payment.membership_request_id", back_populates="membership_request"
    )
    membership: Mapped["Membership | None"] = relationship(
        foreign_keys="Membership.source_request_id", back_populates="source_request", uselist=False
    )


# 22. payment_links
class PaymentLink(Base, TimestampMixin):
    __tablename__ = "payment_links"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_plink_amount_nonneg"),
        Index("ix_plink_request_status", "membership_request_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    membership_request_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("membership_requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gateway_link_id: Mapped[str | None] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    payment_url: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    status: Mapped[PaymentLinkStatus] = mapped_column(
        SAEnum(PaymentLinkStatus, name="payment_link_status", native_enum=False),
        default=PaymentLinkStatus.CREATED,
        nullable=False,
        index=True,
    )
    created_by_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    membership_request: Mapped[MembershipRequest] = relationship(back_populates="payment_links")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])


# 23. recovery_codes (single-use hashed 2FA recovery codes)
class RecoveryCode(Base):
    __tablename__ = "recovery_codes"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 24. password_reset_tokens (cryptographically random 256-bit single-use hashed tokens)
class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# 25. contact_change_requests (verified email/mobile changes with re-auth)
class ContactChangeRequest(Base):
    __tablename__ = "contact_change_requests"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field: Mapped[str] = mapped_column(String(16), nullable=False)  # 'email' or 'phone'
    new_value: Mapped[str] = mapped_column(String(255), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
