import hmac
import logging
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import generate_otp_code, hash_otp_code, utcnow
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


def _format_phone_numbers(target: str, default_country_code: str) -> tuple[str, str]:
    """Return (local_digits, full_digits_with_country_code) for SMS providers."""
    digits = "".join(ch for ch in target if ch.isdigit())
    cc = "".join(ch for ch in (default_country_code or "91") if ch.isdigit()) or "91"
    if len(digits) == 10:
        return digits, f"{cc}{digits}"
    if digits.startswith(cc) and len(digits) == len(cc) + 10:
        return digits[len(cc):], digits
    return digits, digits


def send_sms_otp(
    target: str,
    code: str,
    *,
    expire_minutes: int | None = None,
    purpose_label: str = "Verification",
) -> bool:
    """Send an OTP code via the configured SMS gateway.

    Returns True when dispatched via a live SMS provider, False when no SMS
    provider is configured. Raises HTTP 502 if the configured provider fails.
    """
    import httpx

    cfg = get_settings()
    provider = (cfg.SMS_PROVIDER or "none").strip().lower()
    api_key = (cfg.SMS_API_KEY or "").strip()
    if provider == "none" or not api_key:
        return False

    masked = _mask_target(target)
    local_num, intl_num = _format_phone_numbers(target, cfg.SMS_DEFAULT_COUNTRY_CODE)
    ttl = expire_minutes if expire_minutes is not None else cfg.OTP_EXPIRE_MINUTES
    body_text = (
        f"Your {cfg.APP_NAME} {purpose_label} OTP is {code}. "
        f"It expires in {ttl} minutes. Do not share this code."
    )

    try:
        if provider == "fast2sms":
            route = (cfg.FAST2SMS_ROUTE or "otp").strip().lower()
            payload: dict[str, str] = {
                "route": route,
                "variables_values": code,
                "numbers": local_num,
            }
            if route == "dlt":
                if not cfg.SMS_SENDER_ID.strip() or not cfg.SMS_TEMPLATE_ID.strip():
                    raise ValueError("FAST2SMS_ROUTE=dlt requires SMS_SENDER_ID and SMS_TEMPLATE_ID.")
                payload["sender_id"] = cfg.SMS_SENDER_ID.strip()
                payload["message"] = cfg.SMS_TEMPLATE_ID.strip()
            resp = httpx.post(
                "https://www.fast2sms.com/dev/bulkV2",
                headers={"authorization": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and data.get("return") is False:
                raise RuntimeError(f"Fast2SMS rejected OTP request: {data.get('message', 'unknown error')}")

        elif provider == "msg91":
            template_id = (cfg.SMS_TEMPLATE_ID or "").strip()
            if not template_id:
                raise ValueError("SMS_TEMPLATE_ID is required for MSG91.")
            resp = httpx.post(
                "https://control.msg91.com/api/v5/otp",
                headers={"authkey": api_key, "Content-Type": "application/json"},
                params={
                    "template_id": template_id,
                    "mobile": intl_num,
                    "otp": code,
                    "otp_expiry": str(ttl),
                },
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            if isinstance(data, dict) and str(data.get("type", "")).lower() == "error":
                raise RuntimeError(f"MSG91 rejected OTP request: {data.get('message', 'unknown error')}")

        elif provider == "twilio":
            account_sid = (cfg.TWILIO_ACCOUNT_SID or "").strip()
            from_number = (cfg.TWILIO_FROM_NUMBER or cfg.SMS_SENDER_ID or "").strip()
            if not account_sid or not from_number:
                raise ValueError("TWILIO_ACCOUNT_SID and TWILIO_FROM_NUMBER are required for Twilio.")
            resp = httpx.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json",
                auth=(account_sid, api_key),
                data={
                    "From": from_number,
                    "To": f"+{intl_num}",
                    "Body": body_text,
                },
                timeout=10.0,
            )
            resp.raise_for_status()

        else:
            raise ValueError(f"Unsupported SMS_PROVIDER: {provider}")

        logger.info("Dispatched SMS OTP via %s to %s", provider, masked)
        return True
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        logger.error(
            "SMS OTP provider %s returned HTTP %s for %s",
            provider,
            exc.response.status_code,
            masked,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to send verification SMS right now. Please try again shortly.",
        ) from exc
    except Exception as exc:
        logger.error(
            "Failed to dispatch SMS OTP via %s to %s (%s)",
            provider,
            masked,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to send verification SMS right now. Please try again shortly.",
        ) from exc


def _dispatch_otp(target: str, code: str, purpose: OtpPurpose) -> bool:
    """Dispatch OTP via email or SMS. Returns True if delivered via live email/SMS provider."""
    cfg = get_settings()
    label = purpose.value.replace("_", " ").title()
    masked = _mask_target(target)
    if "@" in target:
        subject = (
            f"{cfg.APP_NAME} — Verify Your Email Address"
            if purpose == OtpPurpose.VERIFY_EMAIL
            else f"{cfg.APP_NAME} — Verification Code"
        )
        plain = (
            f"Your {cfg.APP_NAME} {label} code is: {code}\n\n"
            f"This code expires in {cfg.OTP_EXPIRE_MINUTES} minutes and can only be used once.\n"
            "If you did not request this, you can safely ignore this email."
        )
        html = (
            f"<div style=\"font-family:Inter,Arial,sans-serif;background:#0b0d12;color:#f4f4f5;padding:32px;\">"
            f"<div style=\"max-width:480px;margin:0 auto;background:#141821;border:1px solid #262c3a;border-radius:16px;padding:28px;\">"
            f"<h2 style=\"margin:0 0 8px;color:#ffffff;font-size:20px;\">{cfg.APP_NAME}</h2>"
            f"<p style=\"margin:0 0 18px;color:#a1a1aa;font-size:14px;\">{label} Verification Code</p>"
            f"<div style=\"font-size:32px;letter-spacing:8px;font-weight:700;text-align:center;color:#f97316;"
            f"background:#0b0d12;border:1px solid #262c3a;border-radius:12px;padding:16px 12px;margin:16px 0;\">{code}</div>"
            f"<p style=\"margin:16px 0 0;color:#a1a1aa;font-size:13px;\">This code expires in <strong>{cfg.OTP_EXPIRE_MINUTES} minutes</strong> and can only be used once.</p>"
            f"<p style=\"margin:12px 0 0;color:#71717a;font-size:12px;\">Do not share this code with anyone. If you did not request it, ignore this email.</p>"
            f"</div></div>"
        )
        sent = send_email_sync(target, subject, plain, html_body=html)
        if not sent and _is_dev_log_enabled():
            logger.info("[OTP-DEV] Target=%s Purpose=%s Code=%s", masked, purpose.value, code)
        return sent
    if send_sms_otp(target, code, expire_minutes=cfg.OTP_EXPIRE_MINUTES, purpose_label=label):
        return True
    if _is_dev_log_enabled():
        # STRICTLY guarded: never logs OTP values outside explicit local development mode.
        logger.info("[OTP-DEV] Target=%s Purpose=%s Code=%s", masked, purpose.value, code)
    else:
        logger.warning(
            "OTP delivery provider is not configured for SMS target=%s purpose=%s (code suppressed).",
            masked,
            purpose.value,
        )
    return False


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
        code_hash=hash_otp_code(norm, purpose.value, code),
        expires_at=expires_at,
    )
    db.add(otp)
    db.flush()

    try:
        sent_via_provider = _dispatch_otp(norm, code, purpose)
    except Exception:
        db.rollback()
        raise

    dev_hint = code if (_is_dev_log_enabled() and not sent_via_provider) else None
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

    # Count the attempt atomically before comparing, so parallel guesses cannot share one slot.
    claimed = db.execute(
        update(OtpCode)
        .where(OtpCode.id == otp.id, OtpCode.consumed_at.is_(None), OtpCode.attempts < cfg.OTP_MAX_ATTEMPTS)
        .values(attempts=OtpCode.attempts + 1)
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    db.refresh(otp)
    if not claimed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    expected_hash = hash_otp_code(norm, purpose.value, code)
    if not hmac.compare_digest(otp.code_hash, expected_hash):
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

    used = db.execute(
        update(OtpCode)
        .where(OtpCode.id == otp.id, OtpCode.consumed_at.is_(None))
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if not used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )
    db.refresh(otp)
    return True
