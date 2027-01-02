import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.permissions import ALL_PERMISSION_KEYS
from app.models.entities import Membership, Permission, StaffPermission, User
from app.models.enums import MembershipStatus, UserRole

logger = logging.getLogger(__name__)
settings = get_settings()

ph = PasswordHasher()
bearer_scheme = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_otp_code(target: str, purpose_value: str, code: str) -> str:
    """Compute keyed HMAC-SHA256 hash of an OTP using OTP_HMAC_SECRET (or SECRET_KEY)."""
    cfg = get_settings()
    secret = cfg.effective_otp_hmac_secret.encode("utf-8")
    message = f"{target}:{purpose_value}:{code.strip()}".encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def generate_secure_token(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_otp_code(length: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def create_access_token(
    user_id: UUID,
    role: UserRole,
    token_version: int = 0,
) -> tuple[str, int]:
    cfg = get_settings()
    now_dt = utcnow()
    expires_delta = timedelta(minutes=cfg.ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = now_dt + expires_delta
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role.value,
        "type": "access",
        "tv": int(token_version),
        "iss": cfg.JWT_ISSUER,
        "aud": cfg.JWT_AUDIENCE,
        "iat": int(now_dt.timestamp()),
        "nbf": int(now_dt.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": secrets.token_hex(12),
    }
    token = jwt.encode(payload, cfg.SECRET_KEY, algorithm=ALGORITHM)
    return token, int(expires_delta.total_seconds())


def create_challenge_token(user_id: UUID, purpose: str, expire_minutes: int = 5, token_version: int = 0) -> str:
    """Create a short-lived restricted JWT for 2FA verification or enrollment only."""
    cfg = get_settings()
    now_dt = utcnow()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": purpose,
        "tv": int(token_version),
        "iss": cfg.JWT_ISSUER,
        "aud": cfg.JWT_AUDIENCE,
        "iat": int(now_dt.timestamp()),
        "nbf": int(now_dt.timestamp()),
        "exp": int((now_dt + timedelta(minutes=expire_minutes)).timestamp()),
        "jti": secrets.token_hex(12),
    }
    return jwt.encode(payload, cfg.SECRET_KEY, algorithm=ALGORITHM)


def decode_challenge_token(token: str, allowed_purposes: tuple[str, ...]) -> dict[str, Any]:
    cfg = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != ALGORITHM:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid challenge token algorithm.",
            )
        payload = jwt.decode(
            token,
            cfg.SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=cfg.JWT_ISSUER,
            audience=cfg.JWT_AUDIENCE,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired verification challenge.",
        ) from exc
    if payload.get("type") not in allowed_purposes:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid challenge token purpose.",
        )
    return payload


def decode_access_token(token: str) -> dict[str, Any]:
    cfg = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != ALGORITHM:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token algorithm.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        payload = jwt.decode(
            token,
            cfg.SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=cfg.JWT_ISSUER,
            audience=cfg.JWT_AUDIENCE,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def verify_hmac_sha256(secret: str, message: bytes, signature: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    raw_sub = payload.get("sub")
    if not raw_sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication subject.",
        )
    try:
        user_id = UUID(raw_sub)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication subject.",
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or deactivated.",
        )
    token_version = payload.get("tv")
    if token_version is None or int(token_version) != int(user.token_version or 0):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None
    try:
        return get_current_user(credentials, db)
    except HTTPException:
        return None


def require_customer(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer portal access only.",
        )
    return user


def require_staff_or_owner(user: User = Depends(get_current_user)) -> User:
    if user.role not in (UserRole.OWNER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or staff privileges required.",
        )
    return user


def require_owner(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner/Admin privileges required for this action.",
        )
    return user


def get_user_permissions(db: Session, user: User) -> list[str]:
    """Return live permission keys for a user from the database (never cached in JWT)."""
    if user.role == UserRole.OWNER:
        return sorted(ALL_PERMISSION_KEYS)
    if user.role != UserRole.STAFF:
        return []
    keys = db.scalars(
        select(Permission.permission_key)
        .join(StaffPermission, StaffPermission.permission_id == Permission.id)
        .where(StaffPermission.staff_id == user.id)
    ).all()
    return sorted(keys)


def require_permission(permission_key: str):
    """FastAPI dependency enforcing granular DB-backed permission checks on every call."""

    def _checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account deactivated.",
            )
        if user.role == UserRole.OWNER:
            return user
        if user.role != UserRole.STAFF:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrator or staff privileges required.",
            )
        granted = get_user_permissions(db, user)
        if permission_key not in granted:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied: missing '{permission_key}'.",
            )
        return user

    return _checker


def requires_2fa_enrollment(user: User) -> bool:
    """True when policy demands 2FA for this account and it has not been set up."""
    cfg = get_settings()
    if user.totp_enabled:
        return False
    return (user.role == UserRole.OWNER and cfg.ENFORCE_OWNER_2FA) or (
        user.role == UserRole.STAFF and cfg.REQUIRE_STAFF_2FA
    )


def require_any_permission(db: Session, user: User, *permission_keys: str) -> None:
    """Object-level check for routes shared by customers and admins (customers are checked by owner id)."""
    if user.role in (UserRole.OWNER, UserRole.CUSTOMER):
        return
    if not set(get_user_permissions(db, user)).intersection(permission_keys):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")


def get_active_membership(db: Session, user_id: UUID) -> Membership | None:
    """Return the user's current active, non-expired membership (or None)."""
    now = utcnow()
    return db.scalar(
        select(Membership)
        .where(
            Membership.user_id == user_id,
            Membership.status == MembershipStatus.ACTIVE,
            Membership.end_date >= now,
        )
        .order_by(Membership.end_date.desc())
    )


def require_active_member(
    user: User = Depends(require_customer),
    db: Session = Depends(get_db),
) -> User:
    """Stage-B gate: blocks unapproved, pending, suspended, cancelled, or expired customers."""
    active = get_active_membership(db, user.id)
    if active is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active approved membership required. Check your application status.",
        )
    return user
