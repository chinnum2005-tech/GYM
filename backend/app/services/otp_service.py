import hmac
import logging
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import generate_otp_code, hash_token, utcnow
from app.models.entities import OtpCode
from app.models.enums import OtpPurpose
from app.services.audit import record_audit_log
from app.services.notification_service import send_email_sync

logger = logging.getLogger(__name__)


def _normalize_target(target: str) -> str:
    cleaned = target.strip()
    if "@" in cleaned:
        return cleaned.lower()
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    return digits or cleaned


def _mask_target(target: str) -> str:
    if "@" in target:
        local, _, domain = target.partition("@")
        return f"{local[:2]}***@{domain}"
    return target[-4:].rjust(len(target), "*") if len(target) >= 4 else "****"


def _ensure_utc(dt):
    now = utcnow()
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=now.tzinfo)


def _is_dev_log_enabled() -> bool:
    cfg = get_settings()
    return cfg.ENVIRONMENT.lower() == "development" and bool(cfg.OTP_DEV_LOG_ONLY)


def _dispatch_otp(target: str, code: str, purpose: OtpPurpose) -> None:
    cfg = get_settings()
    label = purpose.value.replace("_", " ").title()
    masked = _mask_target(target)
    if "@" in target:
        send_email_sync(
            target,
            f"{cfg.APP_NAME} - Verification Code",
            f"Your {label} OTP code is {code}. It expires in {cfg.OTP_EXPIRE_MINUTES} minutes. Do not share this code.",
        )
    elif cfg.SMS_PROVIDER.lower() != "none" and cfg.SMS_API_KEY:
        # Provider hook for SMS gateways (MSG91 / Twilio / Fast2SMS) configured via env.
        # Actual HTTP dispatch requires live SMS gateway credentials.
        logger.info("Dispatching SMS OTP via %s to %s", cfg.SMS_PROVIDER, masked)
    elif _is_dev_log_enabled():
        # STRICTLY guarded: never logs OTP values outside explicit local development mode.
        logger.info("[OTP-DEV] Target=%s Purpose=%s Code=%s", masked, purpose.value, code)
    else:
        logger.warning(
            "OTP delivery provider is not configured for SMS target=%s purpose=%s (code suppressed).",
            masked,
            purpose.value,
        )


def issue_otp(
    db: Session,
    target: str,
    purpose: OtpPurpose,
    *,
    ip_address: str | None = None,
    suppress_delivery: bool = False,
) -> tuple[OtpCode | None, str | None]:
    cfg = get_settings()
    norm = _normalize_target(target)
    now = utcnow()

    # Temporary abuse block check
    rate_limiter.check_blocked(f"otp_block:{norm}")
    if ip_address:
        rate_limiter.check_blocked(f"otp_block_ip:{ip_address}")

    # Resend cooldown per target + purpose (DB-backed so it works across workers)
    latest = db.scalar(
        select(OtpCode)
        .where(OtpCode.target == norm, OtpCode.purpose == purpose)
        .order_by(OtpCode.created_at.desc())
    )
    if latest is not None and not suppress_delivery:
        elapsed = (now - _ensure_utc(latest.created_at)).total_seconds()
        if elapsed < cfg.OTP_RESEND_COOLDOWN_SECONDS:
            wait = max(1, int(cfg.OTP_RESEND_COOLDOWN_SECONDS - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait} seconds before requesting another OTP.",
            )

    # Global per-account hourly cap across all IP addresses
    hour_ago = now - timedelta(hours=1)
    recent_count = db.scalar(
        select(func.count(OtpCode.id)).where(
            OtpCode.target == norm,
            OtpCode.created_at >= hour_ago,
        )
    ) or 0
    if recent_count >= cfg.OTP_PER_ACCOUNT_MAX_PER_HOUR and not suppress_delivery:
        rate_limiter.block(f"otp_block:{norm}", cfg.OTP_ABUSE_BLOCK_MINUTES * 60)
        record_audit_log(
            db,
            actor=None,
            action="OTP_ABUSE_RATE_LIMITED",
            entity_type="OtpCode",
            new_value={"target": _mask_target(norm), "purpose": purpose.value, "count_1h": recent_count},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Please try again later.",
        )

    if suppress_delivery:
        # Caller requested user-enumeration-safe no-op when account doesn't exist
        return None, None

    code = generate_otp_code(6)
    expires_at = now + timedelta(minutes=cfg.OTP_EXPIRE_MINUTES)

    # Invalidate prior unused OTPs for the same target & purpose
    existing = db.scalars(
        select(OtpCode).where(
            OtpCode.target == norm,
            OtpCode.purpose == purpose,
            OtpCode.consumed_at.is_(None),
        )
    ).all()
    for row in existing:
        row.consumed_at = now

    otp = OtpCode(
        target=norm,
        purpose=purpose,
        code_hash=hash_token(f"{norm}:{purpose.value}:{code}"),
        expires_at=expires_at,
    )
    db.add(otp)
    db.flush()

    _dispatch_otp(norm, code, purpose)

    dev_hint = code if _is_dev_log_enabled() else None
    return otp, dev_hint


def verify_otp_code(
    db: Session,
    target: str,
    purpose: OtpPurpose,
    code: str,
    *,
    ip_address: str | None = None,
) -> bool:
    cfg = get_settings()
    norm = _normalize_target(target)
    now = utcnow()

    rate_limiter.check_blocked(f"otp_verify_block:{norm}")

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
            detail="Invalid or expired verification code.",
        )

    expires = _ensure_utc(otp.expires_at)
    if expires < now:
        otp.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    if otp.attempts >= cfg.OTP_MAX_ATTEMPTS:
        otp.consumed_at = now
        rate_limiter.block(f"otp_verify_block:{norm}", cfg.OTP_ABUSE_BLOCK_MINUTES * 60)
        record_audit_log(
            db,
            actor=None,
            action="OTP_ABUSE_MAX_ATTEMPTS",
            entity_type="OtpCode",
            entity_id=otp.id,
            new_value={"target": _mask_target(norm), "purpose": purpose.value},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum verification attempts exceeded. Please request a new code later.",
        )

    expected_hash = hash_token(f"{norm}:{purpose.value}:{code.strip()}")
    if not hmac.compare_digest(otp.code_hash, expected_hash):
        otp.attempts += 1
        if otp.attempts >= cfg.OTP_MAX_ATTEMPTS:
            otp.consumed_at = now
            rate_limiter.block(f"otp_verify_block:{norm}", cfg.OTP_ABUSE_BLOCK_MINUTES * 60)
            record_audit_log(
                db,
                actor=None,
                action="OTP_ABUSE_MAX_ATTEMPTS",
                entity_type="OtpCode",
                entity_id=otp.id,
                new_value={"target": _mask_target(norm), "purpose": purpose.value},
                ip_address=ip_address,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum verification attempts exceeded. Please request a new code later.",
            )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    otp.consumed_at = now
    db.flush()
    return True
