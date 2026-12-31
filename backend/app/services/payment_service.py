import hashlib
import json
import logging
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.events import event_broker
from app.core.security import utcnow, verify_hmac_sha256
from app.models.entities import (
    Payment,
    PaymentLink,
    PaymentTransaction,
    Registration,
    User,
)
from app.models.enums import (
    NotificationType,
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

logger = logging.getLogger(__name__)
settings = get_settings()

RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


def _lock_payment(db: Session, payment_id: UUID) -> Payment | None:
    """Lock the payment row for update on PostgreSQL (no-op fallback on SQLite)."""
    stmt = select(Payment).where(Payment.id == payment_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _to_paise(amount: Decimal) -> int:
    return int((money(amount) * Decimal("100")).to_integral_value())


def create_razorpay_order(
    db: Session,
    *,
    registration: Registration,
    user: User,
    idempotency_key: str | None = None,
) -> tuple[Payment, dict[str, Any]]:
    if not settings.razorpay_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Online Razorpay payments are not configured yet. "
                "Please set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in backend/.env "
                "or choose Pay at Gym (Cash / UPI)."
            ),
        )

    if registration.status == RegistrationStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This registration is already completed and paid.",
        )
    if registration.status == RegistrationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cancelled registrations cannot be paid.",
        )

    if idempotency_key:
        existing = db.scalar(
            select(Payment).where(
                Payment.idempotency_key == idempotency_key,
                Payment.user_id == user.id,
            )
        )
        if existing and existing.gateway_order_id:
            return existing, {
                "id": existing.gateway_order_id,
                "amount": _to_paise(existing.amount),
                "currency": existing.currency,
            }

    amount_paise = _to_paise(registration.final_amount)
    if amount_paise <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payable amount must be greater than zero for online checkout.",
        )

    receipt = generate_code("RCP")
    payload = {
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt,
        "notes": {
            "registration_id": str(registration.id),
            "registration_number": registration.registration_number,
            "user_id": str(user.id),
            "plan": registration.plan_name_snapshot,
        },
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{RAZORPAY_API_BASE}/orders",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json=payload,
            )
    except httpx.HTTPError as exc:
        logger.exception("Razorpay order API connection failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Razorpay payment gateway. Please retry.",
        ) from exc

    if resp.status_code not in (200, 201):
        logger.error("Razorpay order failed: %s %s", resp.status_code, resp.text)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment gateway declined order creation. Check Razorpay credentials.",
        )

    rzp_order = resp.json()

    payment = Payment(
        receipt_number=receipt,
        idempotency_key=idempotency_key,
        registration_id=registration.id,
        user_id=user.id,
        amount=money(registration.final_amount),
        currency="INR",
        payment_method=PaymentMethod.RAZORPAY,
        status=PaymentStatus.CREATED,
        gateway_order_id=rzp_order["id"],
    )
    db.add(payment)
    registration.status = RegistrationStatus.PENDING_PAYMENT
    db.flush()

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="ORDER_CREATED",
            status=PaymentStatus.CREATED.value,
            amount=payment.amount,
            raw_payload=rzp_order,
        )
    )
    db.commit()
    db.refresh(payment)
    return payment, rzp_order


def verify_and_capture_razorpay_payment(
    db: Session,
    *,
    payment: Payment,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
    actor: User | None = None,
) -> Payment:
    if not settings.razorpay_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay credentials are not configured.",
        )

    locked = _lock_payment(db, payment.id) or payment
    if locked.gateway_order_id != razorpay_order_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order ID mismatch.",
        )

    # Idempotency & terminal state protection: never revert refunded payments to SUCCESS
    if locked.status in (PaymentStatus.REFUNDED, PaymentStatus.PARTIALLY_REFUNDED):
        return locked
    if locked.status == PaymentStatus.SUCCESS and locked.membership_id is not None:
        return locked
    payment = locked

    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    if not verify_hmac_sha256(settings.RAZORPAY_KEY_SECRET, message, razorpay_signature):
        db.add(
            PaymentTransaction(
                payment_id=payment.id,
                event_type="SIGNATURE_VERIFICATION_FAILED",
                gateway_payment_id=razorpay_payment_id,
                status="FAILED",
                amount=payment.amount,
                raw_payload={"order_id": razorpay_order_id, "payment_id": razorpay_payment_id},
            )
        )
        if payment.status not in (PaymentStatus.SUCCESS, PaymentStatus.REFUNDED, PaymentStatus.PARTIALLY_REFUNDED):
            payment.status = PaymentStatus.FAILED
            payment.failure_reason = "Invalid payment signature."
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment signature verification failed.",
        )

    registration = db.get(Registration, payment.registration_id)
    if registration is None:
        raise HTTPException(status_code=404, detail="Associated registration not found.")
    if registration.status == RegistrationStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Cannot capture payment for a cancelled registration.")

    payment.gateway_payment_id = razorpay_payment_id
    payment.status = PaymentStatus.SUCCESS
    payment.paid_at = utcnow()
    payment.failure_reason = None

    membership = activate_membership_for_registration(
        db,
        registration=registration,
        actor=actor,
        trigger_action="ONLINE_PAYMENT_VERIFIED",
        note=f"Razorpay payment {razorpay_payment_id} verified.",
    )
    payment.membership_id = membership.id

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="PAYMENT_VERIFIED",
            gateway_event_id=f"verify:{razorpay_payment_id}",
            gateway_payment_id=razorpay_payment_id,
            status=PaymentStatus.SUCCESS.value,
            amount=payment.amount,
            raw_payload={
                "razorpay_order_id": razorpay_order_id,
                "razorpay_payment_id": razorpay_payment_id,
            },
        )
    )

    create_notification(
        db,
        user_id=payment.user_id,
        title="Payment Received",
        message=(
            f"We received ₹{payment.amount} for {registration.plan_name_snapshot}. "
            f"Receipt: {payment.receipt_number}."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"payment_id": str(payment.id), "receipt_number": payment.receipt_number},
        email_to=registration.email,
    )

    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": "SUCCESS"})
    return payment


def process_razorpay_webhook(
    db: Session,
    *,
    raw_body: bytes,
    signature: str,
    event_id: str | None = None,
) -> dict[str, Any]:
    if not settings.razorpay_webhook_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAZORPAY_WEBHOOK_SECRET is not configured.",
        )

    if not verify_hmac_sha256(settings.RAZORPAY_WEBHOOK_SECRET, raw_body, signature):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    event_name = payload.get("event", "")
    # Deterministic fallback event ID if X-Razorpay-Event-Id header is omitted
    dedup_key = event_id or ("sha256:" + hashlib.sha256(raw_body).hexdigest())

    # Deduplicate webhook event
    existing_evt = db.scalar(
        select(PaymentTransaction).where(PaymentTransaction.gateway_event_id == dedup_key)
    )
    if existing_evt is not None:
        return {"status": "duplicate_ignored", "event_id": dedup_key}

    # Handle Razorpay Payment Link webhooks FIRST (controlled admin-approval workflow)
    if event_name == "payment_link.paid":
        plink_entity = payload.get("payload", {}).get("payment_link", {}).get("entity", {})
        pay_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        gw_link_id = plink_entity.get("id")
        gw_pay_id = pay_entity.get("id") or f"plink:{gw_link_id}"
        captured_paise = pay_entity.get("amount") or plink_entity.get("amount_paid")
        if gw_link_id:
            pl = db.scalar(select(PaymentLink).where(PaymentLink.gateway_link_id == gw_link_id))
            if pl is not None:
                from app.services.membership_request_service import record_verified_payment_for_request_link

                return record_verified_payment_for_request_link(
                    db,
                    pl=pl,
                    gateway_payment_id=gw_pay_id,
                    captured_amount_paise=captured_paise,
                    raw_payload=payload,
                    dedup_key=dedup_key,
                )
        return {"status": "ignored", "reason": "payment_link_not_found"}

    entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    refund_entity = payload.get("payload", {}).get("refund", {}).get("entity", {})
    order_id = entity.get("order_id")
    payment_id_rzp = entity.get("id") or refund_entity.get("payment_id")

    stmt = None
    if order_id:
        stmt = select(Payment).where(Payment.gateway_order_id == order_id)
    elif payment_id_rzp:
        stmt = select(Payment).where(Payment.gateway_payment_id == payment_id_rzp)
    if stmt is None:
        return {"status": "ignored", "reason": "no_order_or_payment_id", "event": event_name}

    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    payment = db.scalar(stmt)
    if payment is None:
        return {"status": "ignored", "reason": "payment_not_found", "order_id": order_id}

    if event_name in ("payment.captured", "order.paid"):
        # Verify webhook captured amount matches our stored order amount when present
        captured_paise = entity.get("amount")
        expected_paise = _to_paise(payment.amount)
        if captured_paise is not None and int(captured_paise) != expected_paise:
            logger.error(
                "Webhook amount mismatch for %s: got %s expected %s",
                payment.receipt_number,
                captured_paise,
                expected_paise,
            )
            return {"status": "rejected", "reason": "amount_mismatch"}

        # Never revert refunded or partially refunded payments back to SUCCESS
        if payment.status not in (
            PaymentStatus.SUCCESS,
            PaymentStatus.REFUNDED,
            PaymentStatus.PARTIALLY_REFUNDED,
        ):
            reg = db.get(Registration, payment.registration_id)
            if reg is not None and reg.status != RegistrationStatus.CANCELLED:
                payment.status = PaymentStatus.SUCCESS
                payment.gateway_payment_id = payment_id_rzp or payment.gateway_payment_id
                payment.paid_at = payment.paid_at or utcnow()
                membership = activate_membership_for_registration(
                    db,
                    registration=reg,
                    trigger_action="WEBHOOK_CAPTURED",
                    note=f"Razorpay webhook event {event_name}.",
                )
                payment.membership_id = membership.id

        try:
            db.add(
                PaymentTransaction(
                    payment_id=payment.id,
                    event_type=f"WEBHOOK:{event_name}",
                    gateway_event_id=dedup_key,
                    gateway_payment_id=payment_id_rzp,
                    status=payment.status.value,
                    amount=payment.amount,
                    raw_payload=payload,
                )
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            return {"status": "duplicate_ignored", "event_id": dedup_key}
        event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
        return {"status": "processed", "event": event_name}

    if event_name == "payment.failed":
        if payment.status not in (
            PaymentStatus.SUCCESS,
            PaymentStatus.REFUNDED,
            PaymentStatus.PARTIALLY_REFUNDED,
        ):
            payment.status = PaymentStatus.FAILED
            payment.failure_reason = entity.get("error_description") or "Payment failed at gateway."
        db.add(
            PaymentTransaction(
                payment_id=payment.id,
                event_type="WEBHOOK:payment.failed",
                gateway_event_id=dedup_key,
                gateway_payment_id=payment_id_rzp,
                status=PaymentStatus.FAILED.value,
                amount=payment.amount,
                raw_payload=payload,
            )
        )
        db.commit()
        event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
        return {"status": "processed", "event": event_name}

    if event_name in ("refund.processed", "refund.created") and refund_entity:
        refund_paise = refund_entity.get("amount")
        refund_amt = money(Decimal(str(refund_paise)) / Decimal("100")) if refund_paise is not None else Decimal("0.00")
        rzp_refund_id = refund_entity.get("id")
        if rzp_refund_id and payment.gateway_refund_id != rzp_refund_id and refund_amt > 0:
            new_total = min(money(payment.amount), money(payment.refund_amount + refund_amt))
            payment.refund_amount = new_total
            payment.gateway_refund_id = rzp_refund_id
            payment.refund_status = RefundStatus.PROCESSED
            payment.status = (
                PaymentStatus.REFUNDED
                if new_total >= money(payment.amount)
                else PaymentStatus.PARTIALLY_REFUNDED
            )
        db.add(
            PaymentTransaction(
                payment_id=payment.id,
                event_type=f"WEBHOOK:{event_name}",
                gateway_event_id=dedup_key,
                gateway_payment_id=payment_id_rzp,
                status=payment.status.value,
                amount=refund_amt,
                raw_payload=payload,
            )
        )
        db.commit()
        event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
        return {"status": "processed", "event": event_name}

    return {"status": "acknowledged", "event": event_name, "dedup": dedup_key}


def create_offline_payment_request(
    db: Session,
    *,
    registration: Registration,
    user: User,
    payment_method: PaymentMethod,
    notes: str | None = None,
) -> tuple[Payment, str]:
    if payment_method not in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Offline method must be CASH_AT_GYM or UPI_AT_GYM.",
        )

    if registration.status == RegistrationStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration is already completed.",
        )

    # Return existing pending offline payment for this registration to avoid duplicates
    existing = db.scalar(
        select(Payment).where(
            Payment.registration_id == registration.id,
            Payment.status == PaymentStatus.PENDING,
            Payment.payment_method.in_([PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM]),
        )
    )
    gs = get_or_create_settings(db)
    instructions = (
        gs.cash_instructions if payment_method == PaymentMethod.CASH_AT_GYM else gs.upi_instructions
    )
    if existing is not None:
        return existing, instructions

    payment = Payment(
        receipt_number=generate_code("RCP"),
        registration_id=registration.id,
        user_id=user.id,
        amount=money(registration.final_amount),
        currency="INR",
        payment_method=payment_method,
        status=PaymentStatus.PENDING,
        internal_notes=notes,
    )
    db.add(payment)
    registration.status = RegistrationStatus.PENDING_PAYMENT
    db.flush()

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="OFFLINE_REQUESTED",
            status=PaymentStatus.PENDING.value,
            amount=payment.amount,
            raw_payload={"method": payment_method.value, "notes": notes or ""},
        )
    )

    create_notification(
        db,
        user_id=user.id,
        title="Offline Payment Pending",
        message=(
            f"Your {registration.plan_name_snapshot} registration ({registration.registration_number}) "
            f"is awaiting {payment_method.value.replace('_', ' ').title()} payment of ₹{payment.amount}. "
            f"{instructions}"
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"payment_id": str(payment.id)},
    )

    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": "PENDING"})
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
    payment = _lock_payment(db, payment.id) or payment
    if payment.payment_method not in (PaymentMethod.CASH_AT_GYM, PaymentMethod.UPI_AT_GYM):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only offline payments can be manually confirmed.",
        )

    if payment.status != PaymentStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only PENDING offline payments can be confirmed (current status: {payment.status.value}).",
        )

    registration = db.get(Registration, payment.registration_id)
    if registration is None:
        raise HTTPException(status_code=404, detail="Registration not found.")
    if registration.status == RegistrationStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot confirm payment for a cancelled registration.",
        )

    prev = {
        "status": payment.status.value,
        "offline_reference": payment.offline_reference,
    }

    payment.status = PaymentStatus.SUCCESS
    payment.offline_reference = offline_reference.strip()
    if internal_notes is not None:
        payment.internal_notes = internal_notes.strip()
    payment.confirmed_by_id = actor.id
    payment.paid_at = utcnow()

    membership = activate_membership_for_registration(
        db,
        registration=registration,
        actor=actor,
        trigger_action="OFFLINE_PAYMENT_CONFIRMED",
        note=f"Confirmed by {actor.email}. Ref: {payment.offline_reference}",
    )
    payment.membership_id = membership.id

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="OFFLINE_CONFIRMED",
            status=PaymentStatus.SUCCESS.value,
            amount=payment.amount,
            raw_payload={
                "confirmed_by": actor.email,
                "offline_reference": payment.offline_reference,
                "internal_notes": payment.internal_notes,
            },
        )
    )

    record_audit_log(
        db,
        actor=actor,
        action="CONFIRM_OFFLINE_PAYMENT",
        entity_type="Payment",
        entity_id=payment.id,
        previous_value=prev,
        new_value={
            "status": payment.status.value,
            "offline_reference": payment.offline_reference,
            "membership_id": str(membership.id),
            "amount": str(payment.amount),
        },
        ip_address=ip_address,
    )

    create_notification(
        db,
        user_id=payment.user_id,
        title="Payment Confirmed",
        message=(
            f"Your offline payment of ₹{payment.amount} (Ref: {payment.offline_reference}) "
            f"has been confirmed. Receipt: {payment.receipt_number}."
        ),
        notification_type=NotificationType.PAYMENT,
        metadata={"payment_id": str(payment.id)},
        email_to=registration.email,
    )

    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": "SUCCESS"})
    return payment


def initiate_refund(
    db: Session,
    *,
    payment: Payment,
    actor: User,
    reason: str,
    amount: Decimal | None = None,
    ip_address: str | None = None,
) -> Payment:
    payment = _lock_payment(db, payment.id) or payment
    if payment.status not in (PaymentStatus.SUCCESS, PaymentStatus.PARTIALLY_REFUNDED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only successful payments can be refunded.",
        )

    refundable = money(payment.amount - payment.refund_amount)
    refund_amt = money(amount) if amount is not None else refundable
    if refund_amt <= 0 or refund_amt > refundable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Refund amount must be between ₹0.01 and ₹{refundable}.",
        )

    prev = {
        "status": payment.status.value,
        "refund_amount": str(payment.refund_amount),
        "refund_status": payment.refund_status.value,
    }

    gateway_refund_id: str | None = None
    if payment.payment_method == PaymentMethod.RAZORPAY and payment.gateway_payment_id:
        if not settings.razorpay_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Configure Razorpay credentials to process online refunds.",
            )
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    f"{RAZORPAY_API_BASE}/payments/{payment.gateway_payment_id}/refund",
                    auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                    json={"amount": _to_paise(refund_amt), "notes": {"reason": reason}},
                )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to connect to Razorpay for refund.",
            ) from exc

        if resp.status_code not in (200, 201):
            payment.refund_status = RefundStatus.FAILED
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Razorpay refund failed: {resp.text[:250]}",
            )
        gateway_refund_id = resp.json().get("id")

    payment.refund_amount = money(payment.refund_amount + refund_amt)
    payment.refund_reason = reason.strip()
    payment.refund_status = RefundStatus.PROCESSED
    payment.gateway_refund_id = gateway_refund_id
    payment.status = (
        PaymentStatus.REFUNDED
        if payment.refund_amount >= money(payment.amount)
        else PaymentStatus.PARTIALLY_REFUNDED
    )

    db.add(
        PaymentTransaction(
            payment_id=payment.id,
            event_type="REFUND_PROCESSED",
            gateway_payment_id=payment.gateway_payment_id,
            status=payment.status.value,
            amount=refund_amt,
            raw_payload={
                "reason": reason,
                "gateway_refund_id": gateway_refund_id,
                "initiated_by": actor.email,
            },
        )
    )

    record_audit_log(
        db,
        actor=actor,
        action="PROCESS_REFUND",
        entity_type="Payment",
        entity_id=payment.id,
        previous_value=prev,
        new_value={
            "status": payment.status.value,
            "refund_amount": str(payment.refund_amount),
            "refund_reason": reason,
            "gateway_refund_id": gateway_refund_id,
        },
        ip_address=ip_address,
    )

    create_notification(
        db,
        user_id=payment.user_id,
        title="Refund Processed",
        message=f"A refund of ₹{refund_amt} for receipt {payment.receipt_number} has been processed.",
        notification_type=NotificationType.PAYMENT,
        metadata={"payment_id": str(payment.id)},
    )

    db.commit()
    db.refresh(payment)
    event_broker.publish("payment_updated", {"payment_id": str(payment.id), "status": payment.status.value})
    return payment
