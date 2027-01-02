"""RFC 6238 TOTP authenticator helpers, Fernet secret encryption, and recovery codes.

Implemented purely with Python stdlib + cryptography (already installed) — zero extra deps.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _get_fernet() -> Fernet:
    """Derive a deterministic 32-byte Fernet key from SECRET_KEY via SHA-256."""
    secret = get_settings().SECRET_KEY.encode("utf-8")
    digest = hashlib.sha256(b"apex-totp-key:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_totp_secret(raw_secret: str) -> str:
    return _get_fernet().encrypt(raw_secret.encode("utf-8")).decode("utf-8")


def decrypt_totp_secret(encrypted_secret: str) -> str:
    try:
        return _get_fernet().decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Unable to decrypt stored TOTP secret.") from exc


def generate_totp_secret(nbytes: int = 20) -> str:
    """Generate a Base32-encoded 160-bit secret compatible with Google Authenticator / Authy."""
    return base64.b32encode(secrets.token_bytes(nbytes)).decode("ascii").rstrip("=")


def _normalize_b32_secret(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    padding = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * padding), casefold=True)


def generate_totp_code(secret: str, for_time: int | None = None, step: int = 30, digits: int = 6) -> str:
    key = _normalize_b32_secret(secret)
    counter = int((for_time if for_time is not None else time.time()) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits)


def verify_totp_code(secret: str, code: str, window: int = 1, step: int = 30, digits: int = 6) -> bool:
    """Verify a 6-digit TOTP code with ±window step clock-skew tolerance in constant time."""
    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != digits:
        return False
    now = int(time.time())
    matched = False
    for delta in range(-window, window + 1):
        expected = generate_totp_code(secret, for_time=now + (delta * step), step=step, digits=digits)
        if hmac.compare_digest(expected, cleaned):
            matched = True
    return matched


def matched_totp_counter(secret: str, code: str, window: int = 1, step: int = 30) -> int | None:
    """Return the time-step the code belongs to, so callers can refuse to accept it twice."""
    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != 6:
        return None
    now = int(time.time())
    found = None
    for delta in range(-window, window + 1):
        at = now + delta * step
        if hmac.compare_digest(generate_totp_code(secret, for_time=at, step=step), cleaned):
            found = at // step
    return found


def build_totp_uri(secret: str, account_email: str, issuer: str | None = None) -> str:
    label_issuer = (issuer or get_settings().APP_NAME).strip()
    label = quote(f"{label_issuer}:{account_email.strip()}", safe=":")
    return (
        f"otpauth://totp/{label}"
        f"?secret={quote(secret)}"
        f"&issuer={quote(label_issuer)}"
        f"&algorithm=SHA1&digits=6&period=30"
    )


def generate_recovery_codes(count: int = 10) -> list[str]:
    """Generate human-readable single-use recovery codes (e.g. 'AB12-CD34')."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes: list[str] = []
    for _ in range(count):
        part1 = "".join(secrets.choice(alphabet) for _ in range(4))
        part2 = "".join(secrets.choice(alphabet) for _ in range(4))
        codes.append(f"{part1}-{part2}")
    return codes


def normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def hash_recovery_code(code: str) -> str:
    norm = normalize_recovery_code(code)
    return hashlib.sha256(f"apex-recovery:{norm}".encode("utf-8")).hexdigest()
