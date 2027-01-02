from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.customers import serialize_payment
from app.core.database import get_db
from app.core.security import get_current_user, require_any_permission, require_customer
from app.models.entities import Payment, Registration, User
from app.models.enums import PaymentMethod, RegistrationStatus, UserRole
from app.schemas.commerce import OfflinePaymentRequest, PaymentResponse
from app.services.payment_service import create_offline_payment_request
from app.services.pdf_service import generate_receipt_pdf
from app.services.pricing import calculate_price_breakdown, get_or_create_settings

router = APIRouter(tags=["Payments"])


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
    return serialize_payment(payment, instructions=instructions, for_member=True)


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
            elif p.payment_method in (PaymentMethod.UPI_AT_GYM, PaymentMethod.UPI_QR):
                instr = gs.upi_instructions
        results.append(serialize_payment(p, instructions=instr, for_member=True))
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
    require_any_permission(db, user, "view_payments", "confirm_payments")
    return serialize_payment(payment, for_member=user.role == UserRole.CUSTOMER)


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
    require_any_permission(db, user, "view_payments", "confirm_payments")

    reg = db.get(Registration, payment.registration_id) if payment.registration_id else None
    if reg is None and payment.membership_request_id:
        mreq = payment.membership_request
        if mreq is not None:
            cust = mreq.customer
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
