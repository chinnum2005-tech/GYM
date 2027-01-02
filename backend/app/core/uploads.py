"""Secure encrypted image storage for gym UPI QR codes and member payment screenshots.

Production uses **Neon Object Storage** (S3-compatible private bucket with path-style
addressing and SigV4). All objects are encrypted client-side with a dedicated
``FILE_ENCRYPTION_KEY`` (Fernet AES-128-CBC + HMAC-SHA256) with **no fallback to
SECRET_KEY in production**. Images are served exclusively through authenticated
backend API endpoints after permission checks — never via public URLs.

In non-production environments (local development / automated tests) when Neon Object
Storage env vars are unset, falls back cleanly to local ``backend/uploads/{qr|proofs}/``.

Also includes the 90-day payment screenshot retention purge helper (keeps all
payment, receipt, and UTR records intact):
    python -m app.core.uploads --cleanup-expired
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import logging
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings

logger = logging.getLogger(__name__)

UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads"
QR_DIR = UPLOAD_ROOT / "qr"
PROOF_DIR = UPLOAD_ROOT / "proofs"

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB raw upload cap
PROOF_TARGET_BYTES = 155 * 1024    # ~150 KB target for payment screenshots
PROOF_MAX_DIM = 1400               # Keep UTR numbers sharp and readable
QR_MAX_DIM = 1600                  # Keep UPI QR modules crisp and scannable
Image.MAX_IMAGE_PIXELS = 25_000_000  # Decompression-bomb guard

_ALLOWED_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


# ---------------------------------------------------------------------------
# Magic-byte detection & Pillow compression/sanitization
# ---------------------------------------------------------------------------
def _detect_image_mime(data: bytes) -> str | None:
    """Validate image magic bytes (ignores untrusted client Content-Type/filename)."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _process_image(raw: bytes, subdir: str) -> tuple[bytes, str, str]:
    """Validate, strip EXIF/metadata, and optimize image bytes.

    - ``qr``: Lossless PNG (sharp edges for reliable QR scanning).
    - ``proofs``: Compressed WebP targeting ~150 KB while keeping UTR text legible.
    """
    detected = _detect_image_mime(raw)
    if detected is None or detected not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image format. Only real PNG, JPEG, and WEBP images are accepted.",
        )

    try:
        with Image.open(BytesIO(raw)) as opened:
            opened.verify()
        with Image.open(BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)

            if subdir == "qr":
                # Keep QR crisp & lossless as PNG (never apply lossy JPEG/WebP compression)
                mode = "RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB"
                clean = img.convert(mode)
                if max(clean.size) > QR_MAX_DIM:
                    clean.thumbnail((QR_MAX_DIM, QR_MAX_DIM), Image.Resampling.NEAREST)
                out = BytesIO()
                clean.save(out, format="PNG", optimize=True)
                return out.getvalue(), "image/png", "png"

            # Payment screenshot: strip alpha onto white background & resize keeping text legible
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                clean = bg
            else:
                clean = img.convert("RGB")

            if max(clean.size) > PROOF_MAX_DIM:
                clean.thumbnail((PROOF_MAX_DIM, PROOF_MAX_DIM), Image.Resampling.LANCZOS)

            # Iteratively compress WebP targeting ~150 KB with crisp text
            best_bytes = b""
            for quality in (82, 72, 62, 52, 42, 34):
                out = BytesIO()
                clean.save(out, format="WEBP", quality=quality, method=6)
                candidate = out.getvalue()
                best_bytes = candidate
                if len(candidate) <= PROOF_TARGET_BYTES:
                    break

            # If still above target on very high-detail screenshot, shrink one step further
            if len(best_bytes) > PROOF_TARGET_BYTES and max(clean.size) > 1080:
                clean.thumbnail((1080, 1080), Image.Resampling.LANCZOS)
                for quality in (68, 56, 46, 36):
                    out = BytesIO()
                    clean.save(out, format="WEBP", quality=quality, method=6)
                    candidate = out.getvalue()
                    best_bytes = candidate
                    if len(candidate) <= PROOF_TARGET_BYTES:
                        break

            return best_bytes, "image/webp", "webp"
    except HTTPException:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, OSError, ValueError) as exc:
        logger.warning("Rejected invalid or corrupted image upload (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid readable image.",
        ) from exc


# ---------------------------------------------------------------------------
# Dedicated Fernet encryption (NO fallback to SECRET_KEY in production)
# ---------------------------------------------------------------------------
def _get_file_fernet(*, required: bool = False) -> Fernet | None:
    cfg = get_settings()
    raw_key = (cfg.FILE_ENCRYPTION_KEY or "").strip()
    is_prod = cfg.is_production

    if not raw_key:
        if is_prod or required:
            raise RuntimeError(
                "FILE_ENCRYPTION_KEY is required for encrypted object storage (no fallback to SECRET_KEY)."
            )
        return None

    if is_prod and raw_key == (cfg.SECRET_KEY or "").strip():
        raise RuntimeError("FILE_ENCRYPTION_KEY must be separate from SECRET_KEY in production.")

    # Accept either a standard 44-char Fernet key or a >=32-char random passphrase
    try:
        return Fernet(raw_key.encode("utf-8"))
    except Exception:
        if len(raw_key) < 32:
            raise RuntimeError("FILE_ENCRYPTION_KEY must be a valid Fernet key or at least 32 characters.")
        digest = hashlib.sha256(b"md-fitness-file-encryption:" + raw_key.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_image_bytes(data: bytes) -> bytes:
    fernet = _get_file_fernet(required=True)
    assert fernet is not None
    return fernet.encrypt(data)


def decrypt_image_bytes(payload: bytes) -> bytes:
    fernet = _get_file_fernet(required=True)
    assert fernet is not None
    try:
        return fernet.decrypt(payload)
    except (InvalidToken, ValueError) as exc:
        logger.error("Failed to decrypt stored image object (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to decrypt stored image.",
        ) from exc


# ---------------------------------------------------------------------------
# Neon Object Storage S3 client (path-style + SigV4 strictly required)
# ---------------------------------------------------------------------------
def _get_s3_client():
    import boto3
    from botocore.config import Config

    cfg = get_settings()
    if not cfg.object_storage_enabled:
        raise RuntimeError("Neon Object Storage is not configured.")
    return boto3.client(
        "s3",
        endpoint_url=cfg.AWS_ENDPOINT_URL_S3.strip(),
        region_name=(cfg.AWS_REGION or "ap-southeast-1").strip(),
        aws_access_key_id=cfg.AWS_ACCESS_KEY_ID.strip(),
        aws_secret_access_key=cfg.AWS_SECRET_ACCESS_KEY.strip(),
        config=Config(
            s3={"addressing_style": "path"},
            signature_version="s3v4",
            # R2 and other S3-compatible stores do not all accept the default checksum headers.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=5,
            read_timeout=15,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    )


def _is_valid_storage_key(relative_path: str | None) -> bool:
    if not relative_path:
        return False
    norm = relative_path.replace("\\", "/")
    if norm.startswith("/") or ".." in norm.split("/"):
        return False
    parts = norm.split("/")
    return len(parts) == 2 and parts[0] in ("qr", "proofs") and bool(parts[1])


# ---------------------------------------------------------------------------
# Public storage operations used by API routes & tests
# ---------------------------------------------------------------------------
async def save_validated_image(upload: UploadFile, subdir: str) -> tuple[str, str]:
    """Validate, optimize, encrypt, and store an uploaded PNG/JPEG/WEBP image.

    Returns ``(storage_key, stored_mime_type)``.
    """
    if subdir not in ("qr", "proofs"):
        raise ValueError("Invalid upload category.")

    raw = await upload.read(MAX_IMAGE_BYTES + 1)
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image exceeds the maximum allowed size of 5 MB.",
        )

    # Image compression and the storage call block; keep them off the event loop.
    return await run_in_threadpool(_encrypt_and_store, raw, subdir)


def _encrypt_and_store(raw: bytes, subdir: str) -> tuple[str, str]:
    processed, mime, ext = _process_image(raw, subdir)
    cfg = get_settings()

    if cfg.object_storage_enabled or cfg.is_production:
        # Encrypt client-side with dedicated FILE_ENCRYPTION_KEY (no fallback to SECRET_KEY)
        ciphertext = encrypt_image_bytes(processed)
        key = f"{subdir}/{uuid4().hex}.{ext}.enc"
        try:
            client = _get_s3_client()
            client.put_object(
                Bucket=cfg.NEON_BUCKET_NAME.strip(),
                Key=key,
                Body=ciphertext,
                ContentType="application/octet-stream",
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Failed to upload encrypted object to Neon Object Storage (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to store image right now. Please try again shortly.",
            ) from exc
        return key, mime

    # Non-production local disk fallback (encrypts automatically when FILE_ENCRYPTION_KEY is set)
    fernet = _get_file_fernet(required=False)
    target_dir = QR_DIR if subdir == "qr" else PROOF_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    if fernet is not None:
        filename = f"{uuid4().hex}.{ext}.enc"
        payload = fernet.encrypt(processed)
    else:
        filename = f"{uuid4().hex}.{ext}"
        payload = processed
    dest = (target_dir / filename).resolve()
    if not dest.is_relative_to(UPLOAD_ROOT.resolve()):
        raise HTTPException(status_code=400, detail="Invalid upload path.")
    dest.write_bytes(payload)
    return f"{subdir}/{filename}", mime


def read_stored_image(relative_path: str | None) -> tuple[bytes, str]:
    """Read and decrypt a stored image strictly after caller permission checks."""
    if not _is_valid_storage_key(relative_path):
        raise HTTPException(status_code=404, detail="Image not found.")

    assert relative_path is not None
    key = relative_path.replace("\\", "/")
    cfg = get_settings()

    if cfg.object_storage_enabled or (key.endswith(".enc") and cfg.is_production):
        try:
            client = _get_s3_client()
            obj = client.get_object(Bucket=cfg.NEON_BUCKET_NAME.strip(), Key=key)
            raw_obj = obj["Body"].read()
        except HTTPException:
            raise
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404", "NotFound"):
                raise HTTPException(status_code=404, detail="Image file not found.") from exc
            logger.error("Failed to fetch object from Neon Object Storage (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to retrieve image right now.",
            ) from exc
        data = decrypt_image_bytes(raw_obj)
    else:
        base = UPLOAD_ROOT.resolve()
        candidate = (base / key).resolve()
        if not candidate.is_relative_to(base) or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Image file not found.")
        raw_obj = candidate.read_bytes()
        if key.endswith(".enc"):
            data = decrypt_image_bytes(raw_obj)
        else:
            data = raw_obj

    mime = _detect_image_mime(data)
    if mime is None:
        raise HTTPException(status_code=404, detail="Stored image is invalid.")
    return data, mime


def delete_stored_image(relative_path: str | None) -> bool:
    """Safely delete a member proof screenshot under ``proofs/``.

    Never deletes gym UPI QR images (``qr/``) or anything outside allowed paths.
    """
    if not _is_valid_storage_key(relative_path):
        return False
    assert relative_path is not None
    key = relative_path.replace("\\", "/")
    if not key.startswith("proofs/"):
        return False

    cfg = get_settings()
    if cfg.object_storage_enabled or (key.endswith(".enc") and cfg.is_production):
        try:
            client = _get_s3_client()
            client.delete_object(Bucket=cfg.NEON_BUCKET_NAME.strip(), Key=key)
            return True
        except Exception as exc:
            logger.error("Failed to delete object from Neon Object Storage (%s)", type(exc).__name__)
            return False

    base = UPLOAD_ROOT.resolve()
    proofs_base = PROOF_DIR.resolve()
    candidate = (base / key).resolve()
    if not candidate.is_relative_to(proofs_base) or not candidate.is_file():
        return False
    try:
        candidate.unlink()
        return True
    except OSError:
        return False


def storage_status() -> str:
    """Readiness probe: ``connected``, ``unreachable`` or ``local_disk``."""
    cfg = get_settings()
    if not cfg.object_storage_enabled:
        return "local_disk"
    try:
        _get_s3_client().head_bucket(Bucket=cfg.NEON_BUCKET_NAME.strip())
        return "connected"
    except Exception as exc:
        logger.error("Object storage readiness check failed (%s)", type(exc).__name__)
        return "unreachable"


# ---------------------------------------------------------------------------
# 90-day screenshot retention purge (preserves payment & UTR records)
# ---------------------------------------------------------------------------
def cleanup_expired_screenshots(db, *, retention_days: int | None = None) -> int:
    """Delete reviewed payment screenshots older than ``retention_days`` (default 90).

    Strictly preserves all ``Payment``, ``PaymentTransaction``, ``MembershipRequest``,
    and ``payment_reference`` (UTR) records. Only removes the screenshot file and
    clears ``screenshot_path`` / ``screenshot_mime``.
    """
    from sqlalchemy import func, select

    from app.core.security import utcnow
    from app.models.entities import MembershipRequest
    from app.models.enums import MembershipRequestStatus
    from app.services.audit import record_audit_log

    cfg = get_settings()
    days = retention_days if retention_days is not None else int(cfg.SCREENSHOT_RETENTION_DAYS or 90)
    cutoff = utcnow() - timedelta(days=max(1, days))

    reviewed_statuses = (
        MembershipRequestStatus.APPROVED,
        MembershipRequestStatus.REJECTED,
        MembershipRequestStatus.CANCELLED,
    )
    review_ts = func.coalesce(
        MembershipRequest.approved_at,
        MembershipRequest.reviewed_at,
        MembershipRequest.updated_at,
    )
    rows = db.scalars(
        select(MembershipRequest).where(
            MembershipRequest.screenshot_path.is_not(None),
            MembershipRequest.status.in_(reviewed_statuses),
            review_ts <= cutoff,
        )
    ).all()

    purged = 0
    for mreq in rows:
        if delete_stored_image(mreq.screenshot_path):
            purged += 1
        elif cfg.object_storage_enabled:
            continue  # keep the reference so the next run retries the delete
        mreq.screenshot_path = None
        mreq.screenshot_mime = None
        record_audit_log(
            db,
            actor=None,
            action="SCREENSHOT_RETENTION_PURGED",
            entity_type="MembershipRequest",
            entity_id=mreq.id,
            new_value={"retention_days": days, "utr_retained": bool(mreq.payment_reference)},
        )

    if rows:
        db.commit()
    logger.info("Screenshot retention cleanup complete: %d expired request(s), %d file(s) deleted.", len(rows), purged)
    return purged


def _cli() -> None:
    parser = argparse.ArgumentParser(description="MD Fitness encrypted image storage maintenance.")
    parser.add_argument(
        "--cleanup-expired",
        action="store_true",
        help="Delete reviewed payment screenshots older than SCREENSHOT_RETENTION_DAYS (default 90).",
    )
    args = parser.parse_args()
    if args.cleanup_expired:
        from app.core.database import SessionLocal

        db = SessionLocal()
        try:
            count = cleanup_expired_screenshots(db)
            print(f"[retention] Purged {count} expired payment screenshot(s).")
        finally:
            db.close()


if __name__ == "__main__":
    _cli()
