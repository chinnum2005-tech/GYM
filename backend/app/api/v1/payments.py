from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.customers import serialize_payment
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user, require_customer
from app.models.entities import Payment, Registration, User
from app.models.enums import PaymentMethod, RegistrationStatus, UserRole
from app.schemas.commerce import (
    CreateOrderRequest,
    CreateOrderResponse,
    OfflinePaymentRequest,
    PaymentResponse,
    VerifyPaymentRequest,
)
from app.services.payment_service import (
    _to_paise,
    create_offline_payment_request,
    create_razorpay_order,
    process_razorpay_webhook,
    verify_and_capture_razorpay_payment,
)
from app.services.pdf_service import generate_receipt_pdf
from app.services.pricing import calculate_price_breakdown, get_or_create_settings

router = APIRouter(tags=["Payments"])
settings = get_settings()


@router.post("/payments/create-order", response_model=CreateOrderResponse)
def create_order(
    payload: CreateOrderRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    reg = db.get(Registration, payload.registration_id)
    if reg is None or reg.user_id != user.id:
        raise HTTPException(status_code=404, detail="Registration not found.")

    if reg.status == RegistrationStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="This registration is already completed and paid.")
    if reg.status == RegistrationStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Cancelled registrations cannot be paid.")

    # Re-validate live plan price before charging so cached stale prices are never charged.
    # If the customer had a coupon applied and it expired/became invalid, fail loudly instead of overcharging.
    had_coupon = bool(reg.coupon_code_snapshot)
    bd = calculate_price_breakdown(
        db,
        plan_id=reg.plan_id,
        coupon_code=reg.coupon_code_snapshot,
        user_id=user.id,
        strict_coupon=False,
    )
    if had_coupon and bd.coupon_error:
        raise HTTPException(
            status_code=409,
            detail=f"Previously applied coupon is no longer valid: {bd.coupon_error} Please create a fresh registration.",
        )
    reg.plan_name_snapshot = bd.plan.name
    reg.duration_days_snapshot = bd.plan.duration_days
    reg.original_price = bd.original_price
    reg.discount_amount = bd.total_discount
    reg.tax_rate = bd.tax_rate
    reg.tax_amount = bd.tax_amount
    reg.final_amount = bd.final_amount
    reg.coupon_id = bd.coupon.id if bd.coupon else None
    reg.coupon_code_snapshot = bd.coupon.code if bd.coupon else None
    db.flush()

    payment, rzp_order = create_razorpay_order(
        db,
        registration=reg,
        user=user,
        idempotency_key=payload.idempotency_key,
    )
    return CreateOrderResponse(
        payment_id=payment.id,
        receipt_number=payment.receipt_number,
        razorpay_order_id=rzp_order["id"],
        razorpay_key_id=settings.RAZORPAY_KEY_ID,
        amount_paise=_to_paise(payment.amount),
        amount=payment.amount,
        currency=payment.currency,
        customer_name=reg.full_name,
        customer_email=reg.email,
        customer_phone=reg.phone,
        plan_name=reg.plan_name_snapshot,
    )


@router.post("/payments/verify", response_model=PaymentResponse)
def verify_payment(
    payload: VerifyPaymentRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    payment = db.get(Payment, payload.payment_id)
    if payment is None or payment.user_id != user.id:
        raise HTTPException(status_code=404, detail="Payment record not found.")

    updated = verify_and_capture_razorpay_payment(
        db,
        payment=payment,
        razorpay_order_id=payload.razorpay_order_id,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
        actor=user,
    )
    return serialize_payment(updated)


@router.post("/payments/offline-request", response_model=PaymentResponse)
def offline_request(
    payload: OfflinePaymentRequest,
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
):
    reg = db.get(Registration, payload.registration_id)
    if reg is None or reg.user_id != user.id:
        raise HTTPException(status_code=404, detail="Registration not found.")

    if reg.status == RegistrationStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="This registration is already completed.")
    if reg.status == RegistrationStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Cancelled registrations cannot be paid.")

    # Always refresh against live plan pricing before creating pending offline payment
    had_coupon = bool(reg.coupon_code_snapshot)
    bd = calculate_price_breakdown(
        db,
        plan_id=reg.plan_id,
        coupon_code=reg.coupon_code_snapshot,
        user_id=user.id,
        strict_coupon=False,
    )
    if had_coupon and bd.coupon_error:
        raise HTTPException(
            status_code=409,
            detail=f"Previously applied coupon is no longer valid: {bd.coupon_error} Please create a fresh registration.",
        )
    reg.original_price = bd.original_price
    reg.discount_amount = bd.total_discount
    reg.tax_rate = bd.tax_rate
    reg.tax_amount = bd.tax_amount
    reg.final_amount = bd.final_amount
    reg.coupon_id = bd.coupon.id if bd.coupon else None
    reg.coupon_code_snapshot = bd.coupon.code if bd.coupon else None
    db.flush()

    payment, instructions = create_offline_payment_request(
        db,
        registration=reg,
        user=user,
        payment_method=payload.payment_method,
        notes=payload.notes,
    )
    return serialize_payment(payment, instructions=instructions)


@router.get("/payments/history", response_model=list[PaymentResponse])
def payment_history(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    payments = db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc())
    ).all()
    gs = get_or_create_settings(db)
    results = []
    for p in payments:
        instr = None
        if p.status.value == "PENDING":
            if p.payment_method == PaymentMethod.CASH_AT_GYM:
                instr = gs.cash_instructions
            elif p.payment_method == PaymentMethod.UPI_AT_GYM:
                instr = gs.upi_instructions
        results.append(serialize_payment(p, instructions=instr))
    return results


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    if user.role == UserRole.CUSTOMER and payment.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return serialize_payment(payment)


@router.get("/payments/{payment_id}/receipt.pdf")
def download_receipt_pdf(
    payment_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    if user.role == UserRole.CUSTOMER and payment.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")

    reg = db.get(Registration, payment.registration_id) if payment.registration_id else None
    if reg is None and payment.membership_request_id:
        mreq = payment.membership_request
        if mreq is not None:
            cust = mreq.customer
            # Lightweight duck-typed view matching Registration fields for PDF receipt
            from types import SimpleNamespace
            reg = SimpleNamespace(
                registration_number=mreq.request_number,
                full_name=cust.customer_profile.full_name if (cust and cust.customer_profile) else cust.email,
                email=cust.email,
                phone=cust.phone,
                plan_name_snapshot=mreq.plan_name_snapshot,
                duration_days_snapshot=mreq.duration_days_snapshot,
                original_price=mreq.plan_price_snapshot,
                discount_amount=mreq.discount_snapshot,
                tax_rate=mreq.tax_rate_snapshot,
                tax_amount=mreq.tax_amount_snapshot,
                coupon_code_snapshot=mreq.coupon_code_snapshot,
            )
    if reg is None:
        raise HTTPException(status_code=404, detail="Associated registration or request not found.")

    gs = get_or_create_settings(db)
    pdf_bytes = generate_receipt_pdf(payment=payment, registration=reg, gym=gs)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="receipt-{payment.receipt_number}.pdf"'},
    )


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id")
    return process_razorpay_webhook(
        db,
        raw_body=raw_body,
        signature=signature,
        event_id=event_id,
    )
