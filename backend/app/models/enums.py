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


class PaymentMethod(str, Enum):
    RAZORPAY = "RAZORPAY"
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
