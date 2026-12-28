import logging
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import generate_otp_code, hash_token, utcnow
from app.models.entities import OtpCode
from app.models.enums import OtpPurpose
from app.services.notification_service import send_email_sync

logger = logging.getLogger(__name__)
settings = get_settings()


def _normalize_target(target: str) -> str:
    cleaned = target.strip()
    if "@" in cleaned:
        return cleaned.lower()
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    return digits or cleaned


def _dispatch_otp(target: str, code: str, purpose: OtpPurpose) -> None:
    label = purpose.value.replace("_", " ").title()
    if "@" in target:
        send_email_sync(
            target,
            f"{settings.APP_NAME} - Verification Code",
            f"Your {label} OTP code is {code}. It expires in {settings.OTP_EXPIRE_MINUTES} minutes. Do not share this code.",
        )
    elif settings.SMS_PROVIDER.lower() != "none" and settings.SMS_API_KEY:
        # Provider hook for SMS gateways (MSG91 / Twilio / Fast2SMS) configured via env
        logger.info("Dispatching SMS OTP via %s to %s", settings.SMS_PROVIDER, target[-4:].rjust(len(target), "*"))
    else:
        logger.info("[OTP-DEV] Target=%s Purpose=%s Code=%s", target, purpose.value, code)


def issue_otp(db: Session, target: str, purpose: OtpPurpose) -> tuple[OtpCode, str | None]:
    norm = _normalize_target(target)
    code = generate_otp_code(6)
    expires_at = utcnow() + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)

    # Invalidate prior unused OTPs for the same target & purpose
    existing = db.scalars(
        select(OtpCode).where(
            OtpCode.target == norm,
            OtpCode.purpose == purpose,
            OtpCode.consumed_at.is_(None),
        )
    ).all()
    for row in existing:
        row.consumed_at = utcnow()

    otp = OtpCode(
        target=norm,
        purpose=purpose,
        code_hash=hash_token(f"{norm}:{purpose.value}:{code}"),
        expires_at=expires_at,
    )
    db.add(otp)
    db.flush()

    _dispatch_otp(norm, code, purpose)

    # Never expose OTP hint outside explicit local development mode
    dev_hint = code if (settings.ENVIRONMENT.lower() == "development" and settings.OTP_DEV_LOG_ONLY) else None
    return otp, dev_hint


def verify_otp_code(db: Session, target: str, purpose: OtpPurpose, code: str) -> bool:
    norm = _normalize_target(target)
    now = utcnow()
    otp = db.scalar(
        select(OtpCode)
        .where(
            OtpCode.target == norm,
            OtpCode.purpose == purpose,
            OtpCode.consumed_at.is_(None),
        )
        .order_by(OtpCode.created_at.desc())
    )
    if otp is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP found. Please request a new OTP.",
        )

    expires = otp.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    if expires < now:
        otp.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new OTP.",
        )

    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        otp.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum OTP verification attempts exceeded. Please request a new OTP.",
        )

    expected_hash = hash_token(f"{norm}:{purpose.value}:{code.strip()}")
    if otp.code_hash != expected_hash:
        otp.attempts += 1
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP code.",
        )

    otp.consumed_at = now
    db.flush()
    return True
