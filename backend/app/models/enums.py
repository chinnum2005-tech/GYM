from enum import Enum


class UserRole(str, Enum):
    CUSTOMER = "CUSTOMER"
    STAFF = "STAFF"
    OWNER = "OWNER"


class MembershipStatus(str, Enum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    SUSPENDED = "SUSPENDED"


class PaymentStatus(str, Enum):
    CREATED = "CREATED"
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"


class PaymentConfirmationStatus(str, Enum):
    NONE = "NONE"
    AWAITING_ADMIN_CONFIRMATION = "AWAITING_ADMIN_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class PaymentMethod(str, Enum):
    UPI_QR = "UPI_QR"
    CASH_AT_GYM = "CASH_AT_GYM"
    UPI_AT_GYM = "UPI_AT_GYM"


class RegistrationStatus(str, Enum):
    DRAFT = "DRAFT"
    PENDING_PAYMENT = "PENDING_PAYMENT"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class RegistrationType(str, Enum):
    NEW = "NEW"
    RENEWAL = "RENEWAL"


class MembershipRequestStatus(str, Enum):
    REQUESTED = "REQUESTED"
    QR_SENT = "QR_SENT"
    PAYMENT_SUBMITTED = "PAYMENT_SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class PaymentLinkStatus(str, Enum):
    CREATED = "CREATED"
    SENT = "SENT"
    PAID = "PAID"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class StaffInvitationStatus(str, Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class DiscountType(str, Enum):
    PERCENTAGE = "PERCENTAGE"
    FIXED_AMOUNT = "FIXED_AMOUNT"
    SPECIAL_PRICE = "SPECIAL_PRICE"


class NotificationType(str, Enum):
    SYSTEM = "SYSTEM"
    PAYMENT = "PAYMENT"
    MEMBERSHIP = "MEMBERSHIP"
    OFFER = "OFFER"
    ANNOUNCEMENT = "ANNOUNCEMENT"
    EXPIRY_REMINDER = "EXPIRY_REMINDER"


class OtpPurpose(str, Enum):
    VERIFY_MOBILE = "VERIFY_MOBILE"
    VERIFY_EMAIL = "VERIFY_EMAIL"
    LOGIN = "LOGIN"
    PASSWORD_RESET = "PASSWORD_RESET"


class RenewalPolicy(str, Enum):
    STACK_AFTER_EXPIRY = "STACK_AFTER_EXPIRY"
    START_ON_PAYMENT = "START_ON_PAYMENT"


class RefundStatus(str, Enum):
    NONE = "NONE"
    REQUESTED = "REQUESTED"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
