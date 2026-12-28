from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import client_ip, rate_limiter
from app.core.security import (
    create_access_token,
    generate_secure_token,
    get_current_user,
    hash_password,
    hash_token,
    utcnow,
    verify_password,
)
from app.models.entities import AdminProfile, CustomerProfile, RefreshToken, User
from app.models.enums import OtpPurpose, UserRole
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    OtpSendResponse,
    PasswordResetConfirmRequest,
    RefreshRequest,
    RegisterRequest,
    SendOtpRequest,
    UserSummary,
    VerifyOtpRequest,
)
from app.schemas.common import MessageResponse
from app.services.audit import record_audit_log
from app.services.otp_service import _normalize_target, issue_otp, verify_otp_code

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


def _build_user_summary(user: User) -> UserSummary:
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
        created_at=user.created_at,
    )


def _issue_session_tokens(db: Session, user: User, response: Response) -> AuthTokenResponse:
    access_token, expires_in = create_access_token(user.id, user.role)
    raw_refresh = generate_secure_token(48)
    refresh_hash = hash_token(raw_refresh)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)

    response.set_cookie(
        key="refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=f"{settings.API_V1_PREFIX}/auth",
    )
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=_build_user_summary(user),
    )


@router.post("/send-otp", response_model=OtpSendResponse)
def send_otp(payload: SendOtpRequest, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"otp:{client_ip(request)}:{payload.target}", max_requests=5, window_seconds=300)
    _, dev_hint = issue_otp(db, payload.target, payload.purpose)
    db.commit()
    return OtpSendResponse(
        message="Verification code sent successfully.",
        expires_in_seconds=settings.OTP_EXPIRE_MINUTES * 60,
        dev_otp_hint=dev_hint,
    )


@router.post("/verify-otp", response_model=MessageResponse)
def verify_otp(payload: VerifyOtpRequest, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(f"otp_verify:{client_ip(request)}", max_requests=15, window_seconds=300)
    verify_otp_code(db, payload.target, payload.purpose, payload.code)

    norm = _normalize_target(payload.target)
    if payload.purpose == OtpPurpose.VERIFY_MOBILE:
        user = db.scalar(select(User).where(or_(User.phone == norm, User.email == norm)))
        if user:
            if "@" in norm:
                user.is_email_verified = True
            else:
                user.is_mobile_verified = True
    db.commit()
    return MessageResponse(message="OTP verified successfully.")


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_customer(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"register:{client_ip(request)}", max_requests=10, window_seconds=300)
    email = payload.email.lower().strip()
    phone = payload.phone.strip()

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
        new_value={"email": user.email, "phone": user.phone},
        ip_address=client_ip(request),
    )
    return _issue_session_tokens(db, user, response)


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"login:{client_ip(request)}", max_requests=15, window_seconds=300)
    ident = payload.identifier.strip()
    norm_email = ident.lower()
    digits = "".join(ch for ch in ident if ch.isdigit())

    if "@" in ident:
        user = db.scalar(select(User).where(User.email == norm_email))
    else:
        user = db.scalar(select(User).where(or_(User.phone == digits, User.email == norm_email)))

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/mobile or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact gym support.",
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

    return _issue_session_tokens(db, user, response)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"reset:{client_ip(request)}", max_requests=10, window_seconds=300)
    verify_otp_code(db, payload.target, OtpPurpose.PASSWORD_RESET, payload.otp_code)

    norm = _normalize_target(payload.target)
    user = db.scalar(select(User).where(or_(User.email == norm, User.phone == norm)))
    if user is None:
        raise HTTPException(status_code=404, detail="No account matches that email or mobile number.")

    user.password_hash = hash_password(payload.new_password)
    # Revoke all active refresh tokens on password reset
    tokens = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
        )
    ).all()
    now = utcnow()
    for t in tokens:
        t.revoked_at = now
    record_audit_log(
        db,
        actor=user,
        action="PASSWORD_RESET",
        entity_type="User",
        entity_id=user.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return MessageResponse(message="Password updated successfully. Please sign in.")


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
):
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get("refresh_token")
    if not raw_token:
        raise HTTPException(status_code=401, detail="Refresh token missing.")

    token_hash = hash_token(raw_token)
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = utcnow()

    if rt is None or rt.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Refresh token invalid or revoked.")

    expires = rt.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    if expires < now:
        rt.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token expired.")

    user = db.get(User, rt.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable.")

    # Rotate refresh token
    new_raw = generate_secure_token(48)
    new_hash = hash_token(new_raw)
    rt.revoked_at = now
    rt.replaced_by_hash = new_hash
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=new_hash,
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )
    access_token, expires_in = create_access_token(user.id, user.role)
    db.commit()

    response.set_cookie(
        key="refresh_token",
        value=new_raw,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=f"{settings.API_V1_PREFIX}/auth",
    )
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=new_raw,
        expires_in=expires_in,
        user=_build_user_summary(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
):
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get("refresh_token")
    if raw_token:
        rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
        if rt and rt.revoked_at is None:
            rt.revoked_at = utcnow()
            db.commit()
    response.delete_cookie(key="refresh_token", path=f"{settings.API_V1_PREFIX}/auth")
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserSummary)
def get_me(user: User = Depends(get_current_user)):
    return _build_user_summary(user)
