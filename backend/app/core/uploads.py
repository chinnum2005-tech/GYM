"""Secure image upload helper for gym UPI QR codes and member payment screenshots.

Files are stored OUTSIDE any public webroot under backend/uploads/{qr|proofs}/ with
UUID filenames, magic-byte validation (PNG/JPEG/WEBP only), 5 MB size cap, and strict
path-traversal checks. Images are served exclusively via authenticated API endpoints.
"""

from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads"
QR_DIR = UPLOAD_ROOT / "qr"
PROOF_DIR = UPLOAD_ROOT / "proofs"

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB

_ALLOWED_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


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


async def save_validated_image(upload: UploadFile, subdir: str) -> tuple[str, str]:
    """Validate and save an uploaded PNG/JPEG/WEBP image.

    Returns (relative_storage_path, detected_mime_type).
    """
    if subdir not in ("qr", "proofs"):
        raise ValueError("Invalid upload category.")

    # Read up to MAX_IMAGE_BYTES + 1 to reject oversized payloads safely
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

    mime = _detect_image_mime(raw)
    if mime is None or mime not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image format. Only PNG, JPEG, and WEBP images are accepted.",
        )

    ext = _ALLOWED_EXTENSIONS[mime]
    target_dir = QR_DIR if subdir == "qr" else PROOF_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}.{ext}"
    dest = (target_dir / filename).resolve()
    if not dest.is_relative_to(UPLOAD_ROOT.resolve()):
        raise HTTPException(status_code=400, detail="Invalid upload path.")

    dest.write_bytes(raw)
    return f"{subdir}/{filename}", mime


def read_stored_image(relative_path: str | None) -> tuple[bytes, str]:
    """Read a previously stored image safely with strict path containment."""
    if not relative_path:
        raise HTTPException(status_code=404, detail="Image not found.")

    base = UPLOAD_ROOT.resolve()
    candidate = (base / relative_path).resolve()
    if not candidate.is_relative_to(base) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Image file not found.")

    data = candidate.read_bytes()
    mime = _detect_image_mime(data) or "application/octet-stream"
    if mime == "application/octet-stream":
        raise HTTPException(status_code=404, detail="Stored image is invalid.")
    return data, mime


def delete_stored_image(relative_path: str | None) -> bool:
    """Safely delete a member proof image under uploads/proofs/.

    Never deletes gym QR images (uploads/qr/) or anything outside UPLOAD_ROOT.
    """
    if not relative_path:
        return False
    normalized = relative_path.replace("\\", "/").lstrip("/")
    if not normalized.startswith("proofs/"):
        return False
    base = UPLOAD_ROOT.resolve()
    proofs_base = PROOF_DIR.resolve()
    candidate = (base / normalized).resolve()
    if not candidate.is_relative_to(proofs_base) or not candidate.is_file():
        return False
    try:
        candidate.unlink()
        return True
    except OSError:
        return False
