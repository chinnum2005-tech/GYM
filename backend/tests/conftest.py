import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["ENVIRONMENT"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key-for-automated-tests-only-minimum-64-characters-long"
os.environ["RAZORPAY_KEY_ID"] = "rzp_test_key123"
os.environ["RAZORPAY_KEY_SECRET"] = "rzp_test_secret_456"
os.environ["RAZORPAY_WEBHOOK_SECRET"] = "rzp_webhook_secret_789"
os.environ["DATABASE_URL"] = "sqlite://"

from app.core.database import Base, get_db
from app.core.permissions import PERMISSION_DEFINITIONS, ROLE_DEFINITIONS
from app.core.rate_limit import rate_limiter
from app.core.security import hash_password
from app.main import app
from app.models.entities import AdminProfile, MembershipPlan, Permission, Role, StaffPermission, User
from app.models.enums import UserRole
from app.services.pricing import get_or_create_settings
from decimal import Decimal


@pytest.fixture()
def db_session():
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
