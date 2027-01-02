import hmac
import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.permissions import ALL_PERMISSION_KEYS
from app.core.rate_limit import client_ip, rate_limiter
from app.core.security import (
    create_access_token,
    create_challenge_token,
    decode_challenge_token,
    generate_otp_code,
    generate_secure_token,
    get_active_membership,
    get_current_user,
    get_optional_user,
    get_user_permissions,
    hash_password,
    hash_token,
    requires_2fa_enrollment,
    utcnow,
    verify_password,
)
from app.core.totp import (
    build_totp_uri,
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_code,
    matched_totp_counter,
)
from app.models.entities import (
    AdminProfile,
    ContactChangeRequest,
    CustomerProfile,
    MembershipRequest,
    PasswordResetToken,
    Permission,
    RecoveryCode,
    RefreshToken,
    StaffInvitation,
    StaffPermission,
    User,
)
from app.models.enums import (
    OtpPurpose,
    StaffInvitationStatus,
    UserRole,
)
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    ContactChangeConfirmRequest,
    ContactChangeCreateRequest,
    ContactChangeCreateResponse,
    LoginRequest,
    OtpSendResponse,
    PasswordResetConfirmRequest,
    PasswordResetLinkConfirmRequest,
    PasswordResetLinkRequest,
    PasswordResetLinkResponse,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationOtpRequest,
    SendOtpRequest,
    SessionItemResponse,
    TwoFactorDisableRequest,
    TwoFactorEnableRequest,
    TwoFactorEnableResponse,
    TwoFactorEnrollRequest,
    TwoFactorEnrollResponse,
    TwoFactorRegenerateRecoveryRequest,
    TwoFactorVerifyRequest,
    UserSummary,
    VerifyEmailRequest,
    VerifyOtpRequest,
)
from app.schemas.common import MessageResponse
from app.schemas.requests import InvitationAcceptRequest, InvitationVerifyResponse
from app.services.audit import record_audit_log
from app.services.notification_service import send_email_sync
from app.services.otp_service import _mask_target, _normalize_target, issue_otp, send_sms_otp, verify_otp_code

router = APIRouter(prefix="/auth", tags=["Authentication"])

# Pre-computed dummy Argon2 hash used to equalize login timing for unknown accounts.
_DUMMY_PASSWORD_HASH = hash_password("dummy-timing-equalizer-never-matches-123!")


def _ensure_utc(dt):
    now = utcnow()
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=now.tzinfo)


def _is_dev_hint_enabled() -> bool:
    cfg = get_settings()
    return cfg.ENVIRONMENT.lower() == "development" and bool(cfg.OTP_DEV_LOG_ONLY)


def _check_cookie_csrf_origin(request: Request) -> None:
    """Reject cross-site cookie-authenticated state-changing requests from untrusted Origins.

    1. If Origin header is present -> must match CORS_ORIGINS exactly.
    2. Else if Referer header is present -> scheme://netloc must match CORS_ORIGINS.
    3. Else in production -> require X-Requested-With header to block blind form CSRF.
    """
    from urllib.parse import urlparse

    cfg = get_settings()
    allowed = {o.rstrip("/").lower() for o in cfg.CORS_ORIGINS}
    origin = request.headers.get("origin")
    if origin:
        if origin.rstrip("/").lower() not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request blocked.",
            )
        return

    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        ref_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/").lower()
        if ref_origin not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request blocked.",
            )
        return

    if cfg.is_production:
        if request.headers.get("x-requested-with", "").lower() != "xmlhttprequest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing CSRF verification header.",
            )


def _revoke_all_user_tokens(db: Session, user: User) -> int:
    """Revoke every active refresh token and bump token_version so all JWTs die immediately."""
    tokens = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    now = utcnow()
    for t in tokens:
        t.revoked_at = now
    user.token_version = int(user.token_version or 0) + 1
    return len(tokens)


def _invalidate_reset_tokens(db: Session, user_id) -> None:
    """Outstanding reset links must not survive a credential or contact change."""
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.consumed_at.is_(None))
        .values(consumed_at=utcnow())
        .execution_options(synchronize_session=False)
    )


def _set_refresh_cookie(response: Response, raw_refresh: str) -> None:
    cfg = get_settings()
    response.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
        max_age=cfg.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=f"{cfg.API_V1_PREFIX}/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    cfg = get_settings()
    response.delete_cookie(
        key="refresh_token",
        path=f"{cfg.API_V1_PREFIX}/auth",
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
    )


def _build_user_summary(user: User, db: Session | None = None) -> UserSummary:
    if user.role == UserRole.CUSTOMER and user.customer_profile:
        full_name = user.customer_profile.full_name
        profile_completed = user.customer_profile.profile_completed
        designation = None
    elif user.admin_profile:
        full_name = user.admin_profile.full_name
        designation = user.admin_profile.designation
        profile_completed = True
    else:
        full_name = user.email.split("@")[0]
        designation = None
        profile_completed = False

    perms: list[str] = []
    has_active = False
    access_stage = "PUBLIC"

    if user.role == UserRole.OWNER:
        perms = sorted(ALL_PERMISSION_KEYS)
        access_stage = "OWNER"
    elif user.role == UserRole.STAFF:
        perms = get_user_permissions(db, user) if db is not None else []
        access_stage = "STAFF"
    elif user.role == UserRole.CUSTOMER:
        if db is not None:
            active_m = get_active_membership(db, user.id)
            if active_m is not None:
                has_active = True
                access_stage = "ACTIVE_MEMBER"
            else:
                latest_req = db.scalar(
                    select(MembershipRequest)
                    .where(MembershipRequest.customer_id == user.id)
                    .order_by(MembershipRequest.created_at.desc())
                )
                access_stage = latest_req.status.value if latest_req else "REGISTERED"
        else:
            access_stage = "REGISTERED"

    return UserSummary(
        id=user.id,
        email=user.email,
        phone=user.phone,
        role=user.role,
        full_name=full_name,
        designation=designation,
        is_active=user.is_active,
        is_mobile_verified=user.is_mobile_verified,
        is_email_verified=user.is_email_verified,
        profile_completed=profile_completed,
        totp_enabled=bool(user.totp_enabled),
        must_change_password=bool(user.must_change_password),
        permissions=perms,
        has_active_membership=has_active,
        access_stage=access_stage,
        created_at=user.created_at,
    )


def _issue_session_tokens(
    db: Session,
    user: User,
    response: Response,
    request: Request | None = None,
    *,
    family_id: str | None = None,
) -> AuthTokenResponse:
    cfg = get_settings()
    access_token, expires_in = create_access_token(
        user.id, user.role, int(user.token_version or 0)
    )
    raw_refresh = generate_secure_token(48)
    refresh_hash = hash_token(raw_refresh)
    fam = family_id or secrets.token_hex(16)
    ua = (request.headers.get("user-agent", "")[:250] or None) if request else None
    ip = client_ip(request) if request else None

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            family_id=fam,
            user_agent=ua,
            ip_address=ip,
            expires_at=utcnow() + timedelta(days=cfg.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)

    _set_refresh_cookie(response, raw_refresh)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_build_user_summary(user, db),
    )


def _verify_user_2fa_code(db: Session, user: User, raw_code: str) -> tuple[bool, str]:
    """Verify either a 6-digit TOTP code or a single-use recovery code. Returns (ok, method)."""
    if not user.totp_enabled or not user.totp_secret_encrypted:
        return False, "none"
    cleaned = (raw_code or "").strip()
    try:
        secret = decrypt_totp_secret(user.totp_secret_encrypted)
    except ValueError:
        return False, "decrypt_error"

    counter = matched_totp_counter(secret, cleaned)
    if counter is not None:
        # Each time-step is accepted once; the conditional UPDATE also settles parallel requests.
        fresh = db.execute(
            update(User)
            .where(User.id == user.id, or_(User.totp_last_counter.is_(None), User.totp_last_counter < counter))
            .values(totp_last_counter=counter)
            .execution_options(synchronize_session=False)
        ).rowcount
        return (True, "totp") if fresh else (False, "replayed")

    # Fallback: single-use recovery code
    used = db.execute(
        update(RecoveryCode)
        .where(
            RecoveryCode.user_id == user.id,
            RecoveryCode.code_hash == hash_recovery_code(cleaned),
            RecoveryCode.used_at.is_(None),
        )
        .values(used_at=utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    return (True, "recovery_code") if used else (False, "invalid")


def _store_new_recovery_codes(db: Session, user: User, count: int = 10) -> list[str]:
    # Invalidate any previously issued unused recovery codes
    old_codes = db.scalars(
        select(RecoveryCode).where(
            RecoveryCode.user_id == user.id,
            RecoveryCode.used_at.is_(None),
        )
    ).all()
    now = utcnow()
    for oc in old_codes:
        oc.used_at = now

    raw_codes = generate_recovery_codes(count)
    for code in raw_codes:
        db.add(RecoveryCode(user_id=user.id, code_hash=hash_recovery_code(code)))
    db.flush()
    return raw_codes


# ---------------------------------------------------------------------------
# OTP Endpoints
# ---------------------------------------------------------------------------
@router.post("/send-otp", response_model=OtpSendResponse)
def send_otp(payload: SendOtpRequest, request: Request, db: Session = Depends(get_db)):
    cfg = get_settings()
    ip = client_ip(request)
    rate_limiter.check(f"otp_ip:{ip}", max_requests=cfg.OTP_PER_IP_MAX_PER_HOUR, window_seconds=3600)
    rate_limiter.check(
        f"otp_target:{_normalize_target(payload.target)}",
        max_requests=cfg.OTP_PER_ACCOUNT_MAX_PER_HOUR,
        window_seconds=3600,
    )

    norm = _normalize_target(payload.target)
    suppress = False
    if payload.purpose == OtpPurpose.PASSWORD_RESET:
        # User-enumeration protection: do not reveal whether account exists
        exists = db.scalar(select(User.id).where(or_(User.email == norm, User.phone == norm)))
        if exists is None:
            suppress = True

    _, dev_hint = issue_otp(
        db, payload.target, payload.purpose, ip_address=ip, suppress_delivery=suppress
    )
    db.commit()
    return OtpSendResponse(
        message="If the account is eligible, a verification code has been sent.",
        expires_in_seconds=cfg.OTP_EXPIRE_MINUTES * 60,
        dev_otp_hint=dev_hint,
    )


@router.post("/verify-otp", response_model=MessageResponse)
def verify_otp(
    payload: VerifyOtpRequest,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"otp_verify:{ip}", max_requests=15, window_seconds=300)
    norm = _normalize_target(payload.target)

    # Prevent unauthenticated or cross-account mobile/email verification
    if payload.purpose == OtpPurpose.VERIFY_MOBILE:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Please sign in before verifying your mobile number or email.",
            )
        if norm not in (current_user.phone, current_user.email.lower()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only verify your own registered mobile number or email.",
            )

    verify_otp_code(db, payload.target, payload.purpose, payload.code, ip_address=ip)

    if payload.purpose == OtpPurpose.VERIFY_MOBILE and current_user is not None:
        if "@" in norm:
            current_user.is_email_verified = True
        else:
            current_user.is_mobile_verified = True
    db.commit()
    return MessageResponse(message="OTP verified successfully.")


# ---------------------------------------------------------------------------
# Registration & Login (with brute-force protection & 2FA challenge)
# ---------------------------------------------------------------------------
@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_customer(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    email = payload.email.lower().strip()
    phone = payload.phone.strip()

    rate_limiter.check(f"register:{ip}", max_requests=10, window_seconds=300)
    rate_limiter.check(f"register_email:{email}", max_requests=5, window_seconds=900)

    existing_email = db.scalar(select(User).where(User.email == email))
    if existing_email:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    existing_phone = db.scalar(select(User).where(User.phone == phone))
    if existing_phone:
        raise HTTPException(status_code=409, detail="An account with this mobile number already exists.")

    user = User(
        email=email,
        phone=phone,
        password_hash=hash_password(payload.password),
        role=UserRole.CUSTOMER,
        is_active=True,
        is_email_verified=False,
    )
    db.add(user)
    db.flush()

    db.add(
        CustomerProfile(
            user_id=user.id,
            full_name=payload.full_name.strip(),
            profile_completed=False,
        )
    )
    record_audit_log(
        db,
        actor=user,
        action="CUSTOMER_REGISTERED",
        entity_type="User",
        entity_id=user.id,
        new_value={"email": user.email, "phone": _mask_target(user.phone), "email_verified": False},
        ip_address=ip,
    )
    _, dev_hint = issue_otp(db, user.email, OtpPurpose.VERIFY_EMAIL, ip_address=ip)
    db.commit()

    return AuthTokenResponse(
        requires_email_verification=True,
        verification_email=user.email,
        verification_expires_in_seconds=cfg.OTP_EXPIRE_MINUTES * 60,
        message="Account created. Enter the 6-digit verification code sent to your email.",
        dev_otp_hint=dev_hint,
    )


@router.post("/verify-email", response_model=MessageResponse)
def verify_email_otp(
    payload: VerifyEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    email = payload.email.lower().strip()
    rate_limiter.check(f"verify_email_ip:{ip}", max_requests=15, window_seconds=300)
    rate_limiter.check(f"verify_email_addr:{email}", max_requests=10, window_seconds=300)

    verify_otp_code(db, email, OtpPurpose.VERIFY_EMAIL, payload.code, ip_address=ip)

    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    user.is_email_verified = True
    record_audit_log(
        db,
        actor=user,
        action="EMAIL_VERIFIED",
        entity_type="User",
        entity_id=user.id,
        ip_address=ip,
    )
    db.commit()
    return MessageResponse(message="Email verified successfully. Please sign in.")


@router.post("/resend-verification-otp", response_model=OtpSendResponse)
def resend_verification_otp(
    payload: ResendVerificationOtpRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    email = payload.email.lower().strip()
    rate_limiter.check(f"resend_verify_ip:{ip}", max_requests=cfg.OTP_PER_IP_MAX_PER_HOUR, window_seconds=3600)
    rate_limiter.check(f"resend_verify_email:{email}", max_requests=cfg.OTP_PER_ACCOUNT_MAX_PER_HOUR, window_seconds=3600)

    user = db.scalar(select(User).where(User.email == email))
    suppress = user is None or not user.is_active or bool(user.is_email_verified)
    _, dev_hint = issue_otp(
        db, email, OtpPurpose.VERIFY_EMAIL, ip_address=ip, suppress_delivery=suppress
    )
    db.commit()
    return OtpSendResponse(
        message="If that email needs verification, a new 6-digit code has been sent.",
        expires_in_seconds=cfg.OTP_EXPIRE_MINUTES * 60,
        dev_otp_hint=dev_hint,
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    rate_limiter.check(f"login:{ip}", max_requests=20, window_seconds=300)

    ident = payload.identifier.strip()
    norm_email = ident.lower()
    # Applies to unknown identifiers too, so it does not reveal which accounts exist.
    rate_limiter.check(f"login_acct:{norm_email}", max_requests=12, window_seconds=300)
    digits = "".join(ch for ch in ident if ch.isdigit())

    if "@" in ident:
        user = db.scalar(select(User).where(User.email == norm_email))
    else:
        user = db.scalar(select(User).where(or_(User.phone == digits, User.email == norm_email)))

    now = utcnow()
    # Temporary per-account lockout check (never permanent)
    if user is not None and user.locked_until is not None:
        locked_until = _ensure_utc(user.locked_until)
        if locked_until > now:
            wait = max(1, int((locked_until - now).total_seconds()))
            record_audit_log(
                db,
                actor=None,
                action="LOGIN_BLOCKED_LOCKED",
                entity_type="User",
                entity_id=user.id,
                new_value={"identifier": _mask_target(ident)},
                ip_address=ip,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Account temporarily locked due to repeated failed attempts. Try again in {wait} seconds.",
            )
        else:
            user.locked_until = None
            user.failed_login_attempts = 0

    if user is None:
        # Equalize timing to mitigate user enumeration
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        record_audit_log(
            db,
            actor=None,
            action="LOGIN_FAILED",
            entity_type="User",
            new_value={"identifier": _mask_target(ident), "reason": "unknown_account"},
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/mobile or password.",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= cfg.LOGIN_MAX_FAILED_ATTEMPTS:
            # Progressive temporary lockout capped at 60 minutes (never permanent DoS)
            multiplier = min(4, max(1, (user.failed_login_attempts // cfg.LOGIN_MAX_FAILED_ATTEMPTS)))
            lock_minutes = min(60, cfg.LOGIN_LOCKOUT_MINUTES * multiplier)
            user.locked_until = now + timedelta(minutes=lock_minutes)
            record_audit_log(
                db,
                actor=None,
                action="ACCOUNT_LOCKED",
                entity_type="User",
                entity_id=user.id,
                new_value={"attempts": user.failed_login_attempts, "lock_minutes": lock_minutes},
                ip_address=ip,
            )
        else:
            record_audit_log(
                db,
                actor=None,
                action="LOGIN_FAILED",
                entity_type="User",
                entity_id=user.id,
                new_value={"attempts": user.failed_login_attempts},
                ip_address=ip,
            )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/mobile or password.",
        )

    # Generic 401 on deactivated account to avoid leaking account existence/state
    if not user.is_active:
        record_audit_log(
            db,
            actor=None,
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=user.id,
            new_value={"reason": "deactivated"},
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/mobile or password.",
        )

    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before signing in.",
            headers={"X-Auth-Reason": "EMAIL_NOT_VERIFIED"},
        )

    if payload.portal == "admin" and user.role == UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer accounts cannot access the Admin Portal.",
        )
    if payload.portal == "customer" and user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please use the Admin Portal to sign in with a staff or owner account.",
        )

    # Reset failed login counter on verified password
    user.failed_login_attempts = 0
    user.locked_until = None

    # Mandatory/enabled 2FA gate for OWNER (and enabled/required STAFF)
    if user.totp_enabled:
        challenge = create_challenge_token(user.id, "2fa_challenge", expire_minutes=5, token_version=user.token_version or 0)
        db.commit()
        return AuthTokenResponse(
            requires_2fa=True,
            enrollment_required=False,
            challenge_token=challenge,
        )

    if requires_2fa_enrollment(user):
        challenge = create_challenge_token(user.id, "2fa_enroll", expire_minutes=10, token_version=user.token_version or 0)
        db.commit()
        return AuthTokenResponse(
            requires_2fa=True,
            enrollment_required=True,
            challenge_token=challenge,
        )

    action_name = (
        "OWNER_LOGIN"
        if user.role == UserRole.OWNER
        else ("STAFF_LOGIN" if user.role == UserRole.STAFF else "CUSTOMER_LOGIN")
    )
    record_audit_log(
        db,
        actor=user,
        action=action_name,
        entity_type="User",
        entity_id=user.id,
        ip_address=ip,
    )
    return _issue_session_tokens(db, user, response, request)


# ---------------------------------------------------------------------------
# Two-Factor Authentication (TOTP + Single-Use Recovery Codes)
# ---------------------------------------------------------------------------
def _ensure_challenge_current(user: User | None, claims: dict) -> None:
    """A challenge is void once the account is disabled or its sessions were revoked."""
    if user is None or not user.is_active or int(claims.get("tv", -1)) != int(user.token_version or 0):
        raise HTTPException(status_code=401, detail="Account unavailable.")


def _resolve_2fa_user(
    db: Session,
    challenge_token: str | None,
    current_user: User | None,
    allowed_purposes: tuple[str, ...],
) -> tuple[User, bool]:
    """Return (user, is_challenge_flow) from either a restricted challenge token or active session."""
    if challenge_token:
        payload = decode_challenge_token(challenge_token, allowed_purposes)
        user = db.get(User, UUID(payload["sub"]))
        _ensure_challenge_current(user, payload)
        return user, True
    if current_user is not None:
        return current_user, False
    raise HTTPException(status_code=401, detail="Authentication or verification challenge required.")


@router.post("/2fa/enroll", response_model=TwoFactorEnrollResponse)
def two_factor_enroll(
    payload: TwoFactorEnrollRequest,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"2fa_enroll:{client_ip(request)}", max_requests=10, window_seconds=300)
    user, _ = _resolve_2fa_user(db, payload.challenge_token, current_user, ("2fa_enroll",))
    if user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor authentication is already enabled.")

    raw_secret = generate_totp_secret()
    user.totp_secret_encrypted = encrypt_totp_secret(raw_secret)
    user.totp_enabled = False
    user.totp_verified_at = None
    db.commit()

    cfg = get_settings()
    return TwoFactorEnrollResponse(
        secret=raw_secret,
        otpauth_uri=build_totp_uri(raw_secret, user.email, cfg.APP_NAME),
        issuer=cfg.APP_NAME,
        account_email=user.email,
    )


@router.post("/2fa/enable", response_model=TwoFactorEnableResponse)
def two_factor_enable(
    payload: TwoFactorEnableRequest,
    request: Request,
    response: Response,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"2fa_enable:{ip}", max_requests=10, window_seconds=300)
    user, is_challenge = _resolve_2fa_user(db, payload.challenge_token, current_user, ("2fa_enroll",))
    if user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor authentication is already enabled.")
    if not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="Start 2FA enrollment first.")

    secret = decrypt_totp_secret(user.totp_secret_encrypted)
    counter = matched_totp_counter(secret, payload.code)
    if counter is None:
        record_audit_log(
            db,
            actor=user,
            action="2FA_ENABLE_FAILED",
            entity_type="User",
            entity_id=user.id,
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid authenticator code. Please try again.")

    user.totp_enabled = True
    user.totp_verified_at = utcnow()
    user.totp_last_counter = counter
    recovery_codes = _store_new_recovery_codes(db, user, count=10)
    record_audit_log(
        db,
        actor=user,
        action="2FA_ENABLED",
        entity_type="User",
        entity_id=user.id,
        new_value={"role": user.role.value},
        ip_address=ip,
    )
    auth_resp = _issue_session_tokens(db, user, response, request) if is_challenge else None
    if not is_challenge:
        db.commit()
    return TwoFactorEnableResponse(
        message="Two-factor authentication enabled. Save your recovery codes securely.",
        recovery_codes=recovery_codes,
        auth=auth_resp,
    )


@router.post("/2fa/verify", response_model=AuthTokenResponse)
def two_factor_verify(
    payload: TwoFactorVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"2fa_verify:{ip}", max_requests=10, window_seconds=300)
    claims = decode_challenge_token(payload.challenge_token, ("2fa_challenge",))
    user = db.get(User, UUID(claims["sub"]))
    _ensure_challenge_current(user, claims)

    rate_limiter.check_blocked(f"2fa_block:{user.id}")
    rate_limiter.check(f"2fa_user:{user.id}", max_requests=8, window_seconds=300)

    ok, method = _verify_user_2fa_code(db, user, payload.code)
    if not ok:
        record_audit_log(
            db,
            actor=None,
            action="2FA_VERIFY_FAILED",
            entity_type="User",
            entity_id=user.id,
            new_value={"reason": method},
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid authenticator or recovery code.")

    action_name = (
        "OWNER_LOGIN"
        if user.role == UserRole.OWNER
        else ("STAFF_LOGIN" if user.role == UserRole.STAFF else "CUSTOMER_LOGIN")
    )
    record_audit_log(
        db,
        actor=user,
        action=action_name,
        entity_type="User",
        entity_id=user.id,
        new_value={"mfa_method": method},
        ip_address=ip,
    )
    return _issue_session_tokens(db, user, response, request)


@router.post("/2fa/disable", response_model=MessageResponse)
def two_factor_disable(
    payload: TwoFactorDisableRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    rate_limiter.check(f"2fa_manage:{current_user.id}", max_requests=8, window_seconds=300)
    if current_user.role == UserRole.OWNER and cfg.ENFORCE_OWNER_2FA:
        raise HTTPException(
            status_code=403,
            detail="Two-factor authentication is mandatory for the Owner account and cannot be disabled.",
        )
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    ok, _ = _verify_user_2fa_code(db, current_user, payload.code)
    if not ok:
        raise HTTPException(status_code=401, detail="Invalid authenticator or recovery code.")

    current_user.totp_enabled = False
    current_user.totp_secret_encrypted = None
    current_user.totp_verified_at = None
    current_user.totp_last_counter = None
    record_audit_log(
        db,
        actor=current_user,
        action="2FA_DISABLED",
        entity_type="User",
        entity_id=current_user.id,
        ip_address=ip,
    )
    db.commit()
    return MessageResponse(message="Two-factor authentication disabled.")


@router.post("/2fa/recovery-codes/regenerate", response_model=TwoFactorEnableResponse)
def two_factor_regenerate_recovery_codes(
    payload: TwoFactorRegenerateRecoveryRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"2fa_manage:{current_user.id}", max_requests=8, window_seconds=300)
    if not current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor authentication is not enabled.")
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    ok, method = _verify_user_2fa_code(db, current_user, payload.code)
    if not ok or method != "totp":
        raise HTTPException(status_code=401, detail="Valid authenticator TOTP code required.")

    new_codes = _store_new_recovery_codes(db, current_user, count=10)
    record_audit_log(
        db,
        actor=current_user,
        action="2FA_RECOVERY_CODES_REGENERATED",
        entity_type="User",
        entity_id=current_user.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return TwoFactorEnableResponse(
        message="New recovery codes generated. Previous codes are now invalid.",
        recovery_codes=new_codes,
    )


# ---------------------------------------------------------------------------
# CSPRNG Password Reset (Link-Based) + Legacy OTP Reset + Password Change
# ---------------------------------------------------------------------------
@router.post("/password-reset/request", response_model=PasswordResetLinkResponse)
def request_password_reset_link(
    payload: PasswordResetLinkRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    email = payload.email.lower().strip()
    rate_limiter.check(f"pwreset_ip:{ip}", max_requests=10, window_seconds=900)
    rate_limiter.check(f"pwreset_email:{email}", max_requests=3, window_seconds=900)

    user = db.scalar(select(User).where(User.email == email))
    dev_token: str | None = None
    if user is not None and user.is_active:
        now = utcnow()
        # Invalidate prior unused reset tokens
        prior = db.scalars(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.consumed_at.is_(None),
            )
        ).all()
        for row in prior:
            row.consumed_at = now

        raw_token = secrets.token_urlsafe(32)  # 256-bit CSPRNG token
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(minutes=cfg.PASSWORD_RESET_EXPIRE_MINUTES),
            )
        )
        reset_url = f"{cfg.app_base_url}/reset-password?token={raw_token}"
        plain_body = (
            f"Reset your {cfg.APP_NAME} password using this single-use link "
            f"(expires in {cfg.PASSWORD_RESET_EXPIRE_MINUTES} minutes):\n\n"
            f"{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email."
        )
        html_body = (
            f"<div style=\"font-family:Inter,Arial,sans-serif;background:#0b0d12;color:#f4f4f5;padding:32px;\">"
            f"<div style=\"max-width:480px;margin:0 auto;background:#141821;border:1px solid #262c3a;border-radius:16px;padding:28px;\">"
            f"<h2 style=\"margin:0 0 8px;color:#ffffff;font-size:20px;\">{cfg.APP_NAME}</h2>"
            f"<p style=\"margin:0 0 18px;color:#a1a1aa;font-size:14px;\">Password Reset Request</p>"
            f"<p style=\"margin:0 0 20px;color:#e4e4e7;font-size:14px;line-height:1.5;\">Click the button below to choose a new password. This link expires in <strong>{cfg.PASSWORD_RESET_EXPIRE_MINUTES} minutes</strong> and can only be used once.</p>"
            f"<p style=\"text-align:center;margin:24px 0;\">"
            f"<a href=\"{reset_url}\" style=\"display:inline-block;background:#f97316;color:#0b0d12;text-decoration:none;font-weight:700;font-size:14px;padding:12px 24px;border-radius:10px;\">Reset Password</a>"
            f"</p>"
            f"<p style=\"margin:16px 0 0;color:#71717a;font-size:12px;word-break:break-all;\">Or paste this link into your browser:<br>{reset_url}</p>"
            f"<p style=\"margin:12px 0 0;color:#71717a;font-size:12px;\">If you did not request this, you can safely ignore this email.</p>"
            f"</div></div>"
        )
        sent = send_email_sync(
            user.email,
            f"{cfg.APP_NAME} — Password Reset Request",
            plain_body,
            html_body=html_body,
        )
        record_audit_log(
            db,
            actor=None,
            action="PASSWORD_RESET_REQUESTED",
            entity_type="User",
            entity_id=user.id,
            ip_address=ip,
        )
        db.commit()
        if _is_dev_hint_enabled() and not sent:
            dev_token = raw_token

    return PasswordResetLinkResponse(
        message="If an account matches that email, a password reset link has been sent.",
        dev_reset_token=dev_token,
    )


@router.post("/password-reset/confirm", response_model=MessageResponse)
def confirm_password_reset_link(
    payload: PasswordResetLinkConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"pwreset_confirm:{ip}", max_requests=10, window_seconds=300)

    token_hash = hash_token(payload.token.strip())
    rec = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    )
    now = utcnow()
    if rec is None or rec.consumed_at is not None or _ensure_utc(rec.expires_at) < now:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset link.")

    user = db.get(User, rec.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset link.")
    rate_limiter.check(f"pwreset_confirm_email:{user.email}", max_requests=10, window_seconds=300)

    claimed = db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.id == rec.id, PasswordResetToken.consumed_at.is_(None))
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if not claimed:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset link.")
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now
    user.must_change_password = False
    user.failed_login_attempts = 0
    user.locked_until = None
    _revoke_all_user_tokens(db, user)

    record_audit_log(
        db,
        actor=user,
        action="PASSWORD_RESET",
        entity_type="User",
        entity_id=user.id,
        new_value={"method": "csprng_link"},
        ip_address=ip,
    )
    db.commit()
    send_email_sync(
        user.email,
        f"{get_settings().APP_NAME} - Your password was changed",
        "Your password was successfully reset and all previous sessions were signed out. If this wasn't you, contact support immediately.",
    )
    return MessageResponse(message="Password updated successfully. Please sign in.")


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Legacy OTP-based reset hardened against enumeration and session persistence."""
    ip = client_ip(request)
    rate_limiter.check(f"reset:{ip}", max_requests=10, window_seconds=300)
    verify_otp_code(db, payload.target, OtpPurpose.PASSWORD_RESET, payload.otp_code, ip_address=ip)

    norm = _normalize_target(payload.target)
    user = db.scalar(select(User).where(or_(User.email == norm, User.phone == norm)))
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    now = utcnow()
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now
    user.must_change_password = False
    user.failed_login_attempts = 0
    user.locked_until = None
    _revoke_all_user_tokens(db, user)
    _invalidate_reset_tokens(db, user.id)

    record_audit_log(
        db,
        actor=user,
        action="PASSWORD_RESET",
        entity_type="User",
        entity_id=user.id,
        new_value={"method": "otp"},
        ip_address=ip,
    )
    db.commit()
    send_email_sync(
        user.email,
        f"{get_settings().APP_NAME} - Your password was changed",
        "Your password was successfully reset and all active sessions were revoked.",
    )
    return MessageResponse(message="Password updated successfully. Please sign in.")


@router.post("/change-password", response_model=AuthTokenResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"change_password:{current_user.id}", max_requests=8, window_seconds=300)
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=400, detail="New password must differ from current password.")

    current_user.password_hash = hash_password(payload.new_password)
    current_user.password_changed_at = utcnow()
    current_user.must_change_password = False
    _revoke_all_user_tokens(db, current_user)
    _invalidate_reset_tokens(db, current_user.id)
    record_audit_log(
        db,
        actor=current_user,
        action="PASSWORD_CHANGED",
        entity_type="User",
        entity_id=current_user.id,
        ip_address=client_ip(request),
    )
    send_email_sync(
        current_user.email,
        f"{get_settings().APP_NAME} - Security Alert: Password Changed",
        "Your account password was changed and all other active sessions were signed out.",
    )
    return _issue_session_tokens(db, current_user, response, request)


# ---------------------------------------------------------------------------
# Verified Email / Mobile Change
# ---------------------------------------------------------------------------
@router.post("/change-contact/request", response_model=ContactChangeCreateResponse)
def request_contact_change(
    payload: ContactChangeCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    rate_limiter.check(f"contact_change:{current_user.id}", max_requests=5, window_seconds=900)

    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")

    # Extra verification for OWNER account changes
    if current_user.role == UserRole.OWNER and current_user.totp_enabled:
        ok, _ = _verify_user_2fa_code(db, current_user, payload.totp_code or "")
        if not ok:
            raise HTTPException(status_code=401, detail="Valid 2FA code required for owner account changes.")

    if payload.contact_type == "email":
        new_val = payload.new_value.strip().lower()
        if "@" not in new_val:
            raise HTTPException(status_code=400, detail="Enter a valid email address.")
        if db.scalar(select(User).where(User.email == new_val, User.id != current_user.id)):
            raise HTTPException(status_code=409, detail="This email address is already registered.")
    else:
        new_val = "".join(ch for ch in payload.new_value if ch.isdigit())
        if len(new_val) < 10 or len(new_val) > 15:
            raise HTTPException(status_code=400, detail="Enter a valid 10-15 digit mobile number.")
        if db.scalar(select(User).where(User.phone == new_val, User.id != current_user.id)):
            raise HTTPException(status_code=409, detail="This mobile number is already registered.")

    now = utcnow()
    code = generate_otp_code(6)
    req = ContactChangeRequest(
        user_id=current_user.id,
        field=payload.contact_type,
        new_value=new_val,
        code_hash=hash_token(f"{current_user.id}:{payload.contact_type}:{new_val}:{code}"),
        expires_at=now + timedelta(minutes=10),
    )
    db.add(req)
    db.flush()

    sent_via_sms = False
    if payload.contact_type == "email":
        send_email_sync(
            new_val,
            f"{get_settings().APP_NAME} - Verify Your New Email",
            f"Your email change verification code is {code}. It expires in 10 minutes.",
        )
    else:
        try:
            sent_via_sms = send_sms_otp(
                new_val, code, expire_minutes=10, purpose_label="Phone Change"
            )
        except Exception:
            db.rollback()
            raise

    db.commit()
    db.refresh(req)

    dev_hint = code if (_is_dev_hint_enabled() and not sent_via_sms) else None
    return ContactChangeCreateResponse(
        request_id=req.id,
        message=f"Verification code sent to your new {payload.contact_type}.",
        expires_in_seconds=600,
        dev_code_hint=dev_hint,
    )


@router.post("/change-contact/confirm", response_model=UserSummary)
def confirm_contact_change(
    payload: ContactChangeConfirmRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req = db.get(ContactChangeRequest, payload.request_id)
    now = utcnow()
    if req is None or req.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Verification request not found.")
    if req.consumed_at is not None or _ensure_utc(req.expires_at) < now:
        raise HTTPException(status_code=400, detail="Verification request expired or already used.")
    if req.attempts >= 5:
        raise HTTPException(status_code=429, detail="Maximum verification attempts exceeded.")

    expected_hash = hash_token(
        f"{current_user.id}:{req.field}:{req.new_value}:{payload.code.strip()}"
    )
    if not hmac.compare_digest(req.code_hash, expected_hash):
        req.attempts += 1
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    old_email = current_user.email
    old_phone = current_user.phone
    if req.field == "email":
        if db.scalar(select(User).where(User.email == req.new_value, User.id != current_user.id)):
            raise HTTPException(status_code=409, detail="This email address is already registered.")
        current_user.email = req.new_value
        current_user.is_email_verified = True
        prev_val = old_email
    else:
        if db.scalar(select(User).where(User.phone == req.new_value, User.id != current_user.id)):
            raise HTTPException(status_code=409, detail="This mobile number is already registered.")
        current_user.phone = req.new_value
        current_user.is_mobile_verified = True
        prev_val = _mask_target(old_phone)

    req.consumed_at = now
    _invalidate_reset_tokens(db, current_user.id)
    record_audit_log(
        db,
        actor=current_user,
        action="CONTACT_CHANGED",
        entity_type="User",
        entity_id=current_user.id,
        previous_value={req.field: prev_val},
        new_value={
            req.field: req.new_value if req.field == "email" else _mask_target(req.new_value)
        },
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(current_user)

    # Notify previous verified email contact
    send_email_sync(
        old_email,
        f"{get_settings().APP_NAME} - Account {req.field.title()} Changed",
        f"Your account {req.field} was updated. If you did not authorize this change, contact support immediately.",
    )
    return _build_user_summary(current_user, db)


# ---------------------------------------------------------------------------
# Refresh Token Rotation with Reuse Detection, Logout & Active Sessions
# ---------------------------------------------------------------------------
@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
):
    body_token = payload.refresh_token if payload else None
    cookie_token = request.cookies.get("refresh_token")
    if not body_token and cookie_token:
        _check_cookie_csrf_origin(request)
    raw_token = body_token or cookie_token
    if not raw_token:
        raise HTTPException(status_code=401, detail="Refresh token missing.")

    token_hash = hash_token(raw_token)
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = utcnow()

    if rt is None:
        raise HTTPException(status_code=401, detail="Refresh token invalid or revoked.")

    # Reuse detection: an already-rotated/revoked token was presented again!
    if rt.revoked_at is not None:
        user = db.get(User, rt.user_id)
        if rt.family_id:
            family_tokens = db.scalars(
                select(RefreshToken).where(
                    RefreshToken.family_id == rt.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
            ).all()
            for ft in family_tokens:
                ft.revoked_at = now
        if user is not None:
            user.token_version = int(user.token_version or 0) + 1
            record_audit_log(
                db,
                actor=None,
                action="REFRESH_TOKEN_REUSE_DETECTED",
                entity_type="User",
                entity_id=user.id,
                new_value={"family_id": rt.family_id},
                ip_address=client_ip(request),
            )
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=401,
            detail="Session invalidated due to token reuse. Please sign in again.",
        )

    expires = _ensure_utc(rt.expires_at)
    if expires < now:
        rt.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token expired.")

    user = db.get(User, rt.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable.")

    if requires_2fa_enrollment(user):
        raise HTTPException(status_code=401, detail="Two-factor setup required. Please sign in again.")

    # Rotate refresh token within the same family
    cfg = get_settings()
    new_raw = generate_secure_token(48)
    new_hash = hash_token(new_raw)
    fam = rt.family_id or secrets.token_hex(16)
    # Conditional update: of two parallel refreshes with one token, only one may rotate it.
    rotated = db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == rt.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now, replaced_by_hash=new_hash)
        .execution_options(synchronize_session=False)
    ).rowcount
    if not rotated:
        db.rollback()
        raise HTTPException(status_code=401, detail="Refresh token invalid or revoked.")
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=new_hash,
            family_id=fam,
            user_agent=request.headers.get("user-agent", "")[:250] or rt.user_agent,
            ip_address=client_ip(request),
            expires_at=now + timedelta(days=cfg.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    access_token, expires_in = create_access_token(
        user.id, user.role, int(user.token_version or 0)
    )
    db.commit()

    _set_refresh_cookie(response, new_raw)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_build_user_summary(user, db),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
):
    body_token = payload.refresh_token if payload else None
    cookie_token = request.cookies.get("refresh_token")
    if not body_token and cookie_token:
        _check_cookie_csrf_origin(request)
    raw_token = body_token or cookie_token
    if raw_token:
        rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
        if rt and rt.revoked_at is None:
            rt.revoked_at = utcnow()
            db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@router.post("/logout-all", response_model=MessageResponse)
def logout_all_sessions(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = _revoke_all_user_tokens(db, current_user)
    record_audit_log(
        db,
        actor=current_user,
        action="LOGOUT_ALL_SESSIONS",
        entity_type="User",
        entity_id=current_user.id,
        new_value={"revoked_count": count},
        ip_address=client_ip(request),
    )
    db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message=f"Signed out from all sessions ({count} revoked).")


@router.get("/sessions", response_model=list[SessionItemResponse])
def list_active_sessions(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = utcnow()
    cookie_hash = (
        hash_token(request.cookies["refresh_token"])
        if request.cookies.get("refresh_token")
        else None
    )
    sessions = db.scalars(
        select(RefreshToken)
        .where(
            RefreshToken.user_id == current_user.id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at >= now,
        )
        .order_by(RefreshToken.created_at.desc())
    ).all()
    return [
        SessionItemResponse(
            id=s.id,
            user_agent=s.user_agent,
            ip_address=s.ip_address,
            created_at=s.created_at,
            expires_at=s.expires_at,
            is_current=bool(cookie_hash and hmac.compare_digest(s.token_hash, cookie_hash)),
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
def revoke_session(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = db.get(RefreshToken, session_id)
    if s is None or s.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Session not found.")
    if s.revoked_at is None:
        s.revoked_at = utcnow()
        db.commit()
    return MessageResponse(message="Session revoked.")


@router.get("/me", response_model=UserSummary)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _build_user_summary(user, db)


# ---------------------------------------------------------------------------
# Staff Invitation Verification & Single-Use Acceptance
# ---------------------------------------------------------------------------
def _find_valid_invitation(db: Session, raw_token: str) -> StaffInvitation:
    token_hash = hash_token(raw_token.strip())
    inv = db.scalar(
        select(StaffInvitation).where(StaffInvitation.invitation_token_hash == token_hash)
    )
    if inv is None:
        raise HTTPException(status_code=404, detail="Invalid invitation token.")
    if inv.status == StaffInvitationStatus.ACCEPTED:
        raise HTTPException(status_code=400, detail="This invitation has already been used.")
    if inv.status == StaffInvitationStatus.REVOKED:
        raise HTTPException(status_code=400, detail="This invitation has been revoked.")
    now = utcnow()
    expires = _ensure_utc(inv.expires_at)
    if expires < now or inv.status == StaffInvitationStatus.EXPIRED:
        inv.status = StaffInvitationStatus.EXPIRED
        db.commit()
        raise HTTPException(status_code=400, detail="This invitation has expired. Ask the owner to resend.")
    return inv


@router.get("/invitations/verify", response_model=InvitationVerifyResponse)
def verify_staff_invitation(token: str, db: Session = Depends(get_db)):
    inv = _find_valid_invitation(db, token)
    return InvitationVerifyResponse(
        valid=True,
        email=inv.email,
        full_name=inv.full_name,
        designation=inv.designation,
        permission_keys=list(inv.permission_keys or []),
        expires_at=inv.expires_at,
    )


@router.post("/invitations/accept", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def accept_staff_invitation(
    payload: InvitationAcceptRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"accept_invite:{client_ip(request)}", max_requests=10, window_seconds=300)
    inv = _find_valid_invitation(db, payload.token)

    email = inv.email.lower().strip()
    phone = payload.phone or inv.phone
    if not phone:
        raise HTTPException(status_code=400, detail="Please provide a valid 10-15 digit mobile number.")

    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if db.scalar(select(User).where(User.phone == phone)):
        raise HTTPException(status_code=409, detail="An account with this mobile number already exists.")

    staff_user = User(
        email=email,
        phone=phone,
        password_hash=hash_password(payload.password),
        role=UserRole.STAFF,
        is_active=True,
        is_email_verified=True,
        is_mobile_verified=False,
    )
    db.add(staff_user)
    db.flush()

    db.add(
        AdminProfile(
            user_id=staff_user.id,
            full_name=inv.full_name,
            designation=inv.designation,
            permissions={"granted_keys": list(inv.permission_keys or [])},
        )
    )

    valid_keys = [k for k in (inv.permission_keys or []) if k in ALL_PERMISSION_KEYS]
    if valid_keys:
        perms = db.scalars(select(Permission).where(Permission.permission_key.in_(valid_keys))).all()
        for perm in perms:
            db.add(
                StaffPermission(
                    staff_id=staff_user.id,
                    permission_id=perm.id,
                    granted_by_id=inv.invited_by_id,
                )
            )

    inv.status = StaffInvitationStatus.ACCEPTED
    inv.accepted_at = utcnow()
    inv.phone = phone

    record_audit_log(
        db,
        actor=staff_user,
        action="STAFF_ACTIVATED",
        entity_type="User",
        entity_id=staff_user.id,
        new_value={"email": email, "designation": inv.designation, "permissions": valid_keys},
        ip_address=client_ip(request),
    )
    if requires_2fa_enrollment(staff_user):
        db.commit()
        return AuthTokenResponse(
            requires_2fa=True,
            enrollment_required=True,
            challenge_token=create_challenge_token(staff_user.id, "2fa_enroll", expire_minutes=10),
        )
    return _issue_session_tokens(db, staff_user, response, request)
