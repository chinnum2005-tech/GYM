"""Manual payment management service (UPI QR, Cash at Gym, UPI at Gym).

Zero online payment gateway integrations. All memberships require manual owner
or authorized-staff verification and approval before activation.
"""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.events import event_broker
from app.core.security import utcnow
from app.models.entities import Payment, PaymentTransaction, Registration, User
from app.models.enums import (
    NotificationType,
    PaymentConfirmationStatus,
    PaymentMethod,
    PaymentStatus,
    RefundStatus,
    RegistrationStatus,
)
from app.services.audit import record_audit_log
from app.services.membership_service import (
    activate_membership_for_registration,
    generate_code,
)
from app.services.notification_service import create_notification
from app.services.pricing import get_or_create_settings, money


def _lock_payment(db: Session, payment_id: UUID) -> Payment | None:
    """Lock the payment row for update on PostgreSQL (no-op fallback on SQLite)."""
    stmt = select(Payment).where(Payment.id == payment_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def ensure_reference_unused(db: Session, reference: str, payment_id: UUID | None) -> None:
    """One UTR / receipt number can pay for one thing only."""
    norm = reference.replace(" ", "").lower()
    if db.bind and db.bind.dialect.name == "postgresql":
        # Held until commit, so two approvals of the same reference run one after the other.
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(norm))))
    stmt = select(Payment.receipt_number).where(
        func.lower(func.replace(Payment.offline_reference, " ", "")) == norm,
        Payment.status.in_(
            [PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
        ),
    )
    if payment_id is not None:
        stmt = stmt.where(Payment.id != payment_id)
    receipt = db.scalar(stmt.limit(1))
    if receipt:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This transaction reference was already used on receipt {receipt}.",
        )


def create_offline_payment_request(
    db: Session,
    *,
    registration: Registration,
    user: User,
    payment_method: PaymentMethod,
    notes: str | None = None,
) -> tuple[Payment, str]:
    if payment_method not in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM, PaymentMethod.UPI_QR):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select a supported manual payment method (UPI QR, UPI at Gym, or Cash at Gym).",
        )

    existing_pending = db.scalar(
        select(Payment).where(
            Payment.registration_id == registration.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    gs = get_or_create_settings(db)
    instructions = gs.cash_instructions if payment_method == PaymentMethod.CASH_AT_GYM else gs.upi_instructions

    if existing_pending is not None:
        existing_pending.payment_method = payment_method
        existing_pending.amount = money(registration.final_amount)
        if notes:
            existing_pending.internal_notes = notes
        db.commit()
        db.refresh(existing_pending)
        return existing_pending, instructions

    payment = Payment(
        receipt_number=generate_code("RCP"),
        registration_id=registration.id,
        user_id=user.id,
        amount=money(registration.final_amount),
        currency="INR",
        payment_method=payment_method,
        status=PaymentStatus.PENDING,
        confirmation_status=PaymentConfirmationStatus.AWAITING_ADMIN_CONFIRMATION,
        internal_notes=notes,
    )
    db.add(payment)
    registration.status = RegistrationStatus.PENDING_PAYMENT
    db.flush()

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="MANUAL_PAYMENT_REQUESTED",
            status=PaymentStatus.PENDING.value,
            amount=payment.amount,
            raw_payload={"payment_method": payment_method.value, "notes": notes},
        )
    )
    create_notification(
        db,
        user_id=user.id,
        title="Payment Request Pending Verification",
        message=(
            f"Your request ({registration.registration_number}) for ₹{payment.amount} "
            f"is pending manual verification. Membership activates only after admin approval."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"payment_id": str(payment.id)},
        email_to=registration.email,
    )
    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
    return payment, instructions


def confirm_offline_payment(
    db: Session,
    *,
    payment: Payment,
    actor: User,
    offline_reference: str,
    internal_notes: str | None = None,
    ip_address: str | None = None,
) -> Payment:
    admin = actor
    locked = _lock_payment(db, payment.id)
    if locked is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    payment = locked

    if payment.status == PaymentStatus.SUCCESS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This payment has already been approved and confirmed.",
        )
    if payment.status != PaymentStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only PENDING payments can be approved (current status: {payment.status.value}).",
        )
    if not offline_reference or len(offline_reference.strip()) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid transaction/receipt reference is required to approve payment.",
        )

    reg = db.get(Registration, payment.registration_id) if payment.registration_id else None
    if reg is None:
        raise HTTPException(
            status_code=400,
            detail="Use the Payment Requests queue to approve UPI QR membership requests.",
        )

    if reg.status not in (RegistrationStatus.DRAFT, RegistrationStatus.PENDING_PAYMENT):
        raise HTTPException(status_code=400, detail=f"This registration is {reg.status.value} and cannot be activated.")
    ensure_reference_unused(db, offline_reference.strip(), payment.id)

    now = utcnow()
    payment.status = PaymentStatus.SUCCESS
    payment.confirmation_status = PaymentConfirmationStatus.CONFIRMED
    payment.offline_reference = offline_reference.strip()
    payment.internal_notes = internal_notes
    payment.confirmed_by_id = admin.id
    payment.confirmed_at = now
    payment.verified_at = now
    payment.paid_at = now

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="MANUAL_PAYMENT_APPROVED",
            status=PaymentStatus.SUCCESS.value,
            amount=payment.amount,
            raw_payload={
                "offline_reference": payment.offline_reference,
                "confirmed_by": str(admin.id),
                "internal_notes": internal_notes,
            },
        )
    )
    membership = activate_membership_for_registration(
        db,
        registration=reg,
        actor=admin,
        trigger_action="MANUAL_PAYMENT_APPROVED",
        note=f"Approved by {admin.email} (ref: {payment.offline_reference})",
    )
    payment.membership_id = membership.id
    record_audit_log(
        db,
        actor=admin,
        action="APPROVE_MANUAL_PAYMENT",
        entity_type="Payment",
        entity_id=payment.id,
        previous_value={"status": PaymentStatus.PENDING.value},
        new_value={
            "status": PaymentStatus.SUCCESS.value,
            "method": payment.payment_method.value,
            "offline_reference": payment.offline_reference,
            "amount": str(payment.amount),
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": "SUCCESS"})
    event_broker.publish("dashboard_updated", {"reason": "manual_payment_approved"})
    return payment


def initiate_refund(
    db: Session,
    *,
    payment: Payment,
    actor: User,
    amount: Decimal | None,
    reason: str,
    ip_address: str | None = None,
) -> Payment:
    """Record a manual refund (cash/UPI returned directly by the gym owner)."""
    admin = actor
    locked = _lock_payment(db, payment.id)
    if locked is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    payment = locked

    if payment.status not in (PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only successful payments can be refunded.",
        )

    already_refunded = money(payment.refund_amount)
    max_refundable = money(money(payment.amount) - already_refunded)
    if max_refundable <= Decimal("0.00"):
        raise HTTPException(status_code=400, detail="This payment has already been fully refunded.")

    refund_amt = max_refundable if amount is None else money(amount)
    if refund_amt <= Decimal("0.00") or refund_amt > max_refundable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Refund amount must be between ₹0.01 and ₹{max_refundable}.",
        )

    prev_status = payment.status.value
    payment.refund_amount = money(already_refunded + refund_amt)
    payment.refund_reason = reason
    payment.refund_status = RefundStatus.PROCESSED
    payment.status = (
        PaymentStatus.REFUNDED
        if payment.refund_amount >= money(payment.amount)
        else PaymentStatus.PARTIALLY_REFUNDED
    )
    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="MANUAL_REFUND_RECORDED",
            status=payment.status.value,
            amount=refund_amt,
            raw_payload={"reason": reason, "refunded_by": str(admin.id)},
        )
    )
    record_audit_log(
        db,
        actor=admin,
        action="RECORD_MANUAL_REFUND",
        entity_type="Payment",
        entity_id=payment.id,
        previous_value={"status": prev_status, "refund_amount": str(already_refunded)},
        new_value={"status": payment.status.value, "refund_amount": str(payment.refund_amount), "reason": reason},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
    return payment
