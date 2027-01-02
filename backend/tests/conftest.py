import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["ENVIRONMENT"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key-for-automated-tests-only-minimum-64-characters-long"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["ENFORCE_OWNER_2FA"] = "false"

# Optional: run the same tests against a real, disposable PostgreSQL database.
PG_URL = os.environ.get("TEST_DATABASE_URL", "")

from app.core import uploads
from app.core.database import Base, get_db
from app.core.permissions import PERMISSION_DEFINITIONS, ROLE_DEFINITIONS
from app.core.rate_limit import rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models.entities import AdminProfile, MembershipPlan, Permission, Role, StaffPermission, User
from app.models.enums import UserRole
from app.services.pricing import get_or_create_settings
from decimal import Decimal


# Keep test images out of the developer's real upload folder.
uploads.UPLOAD_ROOT = Path(tempfile.mkdtemp(prefix="mdf-test-uploads-"))
uploads.QR_DIR = uploads.UPLOAD_ROOT / "qr"
uploads.PROOF_DIR = uploads.UPLOAD_ROOT / "proofs"


@pytest.fixture()
def db_session():
    if PG_URL:
        # Tables are dropped after every test, so refuse anything but a throwaway database.
        if "test" not in (make_url(PG_URL).database or ""):
            raise RuntimeError("TEST_DATABASE_URL must name a disposable database containing 'test'.")
        engine = create_engine(PG_URL, future=True, pool_size=20)
    else:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _fk(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = TestingSession()

    get_or_create_settings(db)

    for rname, rdesc in ROLE_DEFINITIONS:
        db.add(Role(name=rname, description=rdesc))
    perm_map = {}
    for key, label, desc in PERMISSION_DEFINITIONS:
        perm = Permission(permission_key=key, label=label, description=desc)
        db.add(perm)
        db.flush()
        perm_map[key] = perm

    owner = User(
        email="owner@test.gym",
        phone="9000000001",
        password_hash=hash_password("OwnerPass@123"),
        role=UserRole.OWNER,
        is_active=True,
        is_mobile_verified=True,
        is_email_verified=True,
    )
    db.add(owner)
    db.flush()
    db.add(AdminProfile(user_id=owner.id, full_name="Test Owner", designation="Owner"))

    staff = User(
        email="staff@test.gym",
        phone="9000000002",
        password_hash=hash_password("StaffPass@123"),
        role=UserRole.STAFF,
        is_active=True,
        is_mobile_verified=True,
        is_email_verified=True,
    )
    db.add(staff)
    db.flush()
    db.add(AdminProfile(user_id=staff.id, full_name="Test Staff", designation="Staff"))
    for pk in ("view_dashboard", "view_customers", "view_payments", "confirm_payments"):
        db.add(StaffPermission(staff_id=staff.id, permission_id=perm_map[pk].id, granted_by_id=owner.id))

    monthly = MembershipPlan(
        name="Monthly",
        slug="monthly",
        description="30-day access",
        duration_days=30,
        original_price=Decimal("1500.00"),
        offer_price=None,
        facilities=["Gym Floor"],
        is_active=True,
    )
    db.add(monthly)
    db.commit()

    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(db_session):
    rate_limiter.reset()

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login_token(client: TestClient, identifier: str, password: str, portal: str | None = None) -> str:
    payload = {"identifier": identifier, "password": password}
    if portal:
        payload["portal"] = portal
    r = client.post("/api/v1/auth/login", json=payload)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def register_and_verify(client: TestClient, payload: dict):
    """Register a customer and complete email OTP verification (returning the verify Response)."""
    import re
    from unittest.mock import patch

    sent_bodies: list[str] = []

    def _capture_email(_to, _subject, body, *, html_body=None):
        sent_bodies.append(body)
        return True

    with patch("app.services.otp_service.send_email_sync", side_effect=_capture_email):
        reg = client.post("/api/v1/auth/register", json=payload)
    assert reg.status_code == 201, reg.text
    data = reg.json()
    if data.get("requires_email_verification"):
        code = data.get("dev_otp_hint")
        if not code and sent_bodies:
            m = re.search(r"\b(\d{6})\b", sent_bodies[-1])
            code = m.group(1) if m else None
        assert code, "Expected verification OTP to be sent during register_and_verify"
        vr = client.post(
            "/api/v1/auth/verify-email",
            json={"email": payload["email"], "code": code},
        )
        assert vr.status_code == 200, vr.text
        lr = client.post(
            "/api/v1/auth/login",
            json={"identifier": payload["email"], "password": payload["password"]},
        )
        assert lr.status_code == 200, lr.text
        return lr
    return reg
