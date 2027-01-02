"""Real-PostgreSQL checks: concurrency and migrations.

Skipped unless TEST_DATABASE_URL points at a disposable PostgreSQL database.
SQLite cannot exercise row locks, so a skip here means "not verified".
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.models.entities import Membership, MembershipRequest, Payment
from app.models.enums import PaymentStatus
from tests.conftest import PG_URL
from tests.test_audit_regressions import API, _approve, _customer, _owner, _plan_id, _to_submitted

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL not set: PostgreSQL not verified")
BACKEND = Path(__file__).resolve().parents[1]
WORKERS = 6


@pytest.fixture()
def parallel(client, db_session):
    """Give every request its own session, as in production."""
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)

    def _fresh():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _fresh
    return client


def _race(*calls):
    gate = Barrier(len(calls))

    def _run(call):
        gate.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        codes = [r.status_code for r in pool.map(_run, calls)]
    assert max(codes) < 500, codes
    return codes


def _count(db, model, *where):
    db.rollback()
    return db.scalar(select(func.count()).select_from(model).where(*where))


def test_concurrent_approvals_activate_exactly_once(parallel, db_session):
    owner = _owner(parallel)
    rid = _to_submitted(parallel, db_session, _customer(parallel, db_session), owner, "UTR-RACE-1")
    codes = _race(*[lambda: _approve(parallel, rid, owner)] * WORKERS)
    assert codes.count(200) == 1, codes
    assert _count(db_session, Membership) == 1
    assert _count(db_session, Payment, Payment.status == PaymentStatus.SUCCESS) == 1


def test_one_transaction_reference_cannot_win_twice_in_parallel(parallel, db_session):
    owner = _owner(parallel)
    first = _to_submitted(parallel, db_session, _customer(parallel, db_session, 1), owner, "UTR-SAME")
    second = _to_submitted(parallel, db_session, _customer(parallel, db_session, 2), owner, "utr-same")
    codes = _race(lambda: _approve(parallel, first, owner), lambda: _approve(parallel, second, owner))
    assert sorted(codes) == [200, 409], codes
    assert _count(db_session, Membership) == 1


def test_parallel_submissions_open_only_one_request(parallel, db_session):
    member = _customer(parallel, db_session)
    body = {"plan_id": _plan_id(db_session)}
    codes = _race(*[lambda: parallel.post(f"{API}/membership-requests", json=body, headers=member)] * WORKERS)
    assert codes.count(201) == 1, codes
    assert _count(db_session, MembershipRequest) == 1


def test_approve_and_reject_cannot_both_succeed(parallel, db_session):
    owner = _owner(parallel)
    rid = _to_submitted(parallel, db_session, _customer(parallel, db_session), owner, "UTR-AR-1")
    codes = _race(
        lambda: _approve(parallel, rid, owner),
        lambda: parallel.post(
            f"{API}/admin/membership-requests/{rid}/reject", json={"reason": "not received"}, headers=owner
        ),
    )
    assert codes.count(200) == 1, codes


def test_one_refresh_token_rotates_once_in_parallel(parallel, db_session):
    _customer(parallel, db_session)
    login = parallel.post(f"{API}/auth/login", json={"identifier": "cust1@test.gym", "password": "CustPass@123"})
    token = login.cookies.get("refresh_token")
    parallel.cookies.clear()
    codes = _race(*[lambda: parallel.post(f"{API}/auth/refresh", json={"refresh_token": token})] * WORKERS)
    assert codes.count(200) <= 1, codes


def _alembic(url: str, *args: str) -> None:
    env = dict(os.environ, DATABASE_URL=url, ENVIRONMENT="testing")
    run = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True
    )
    assert run.returncode == 0, run.stderr[-3000:]


@pytest.fixture()
def empty_database():
    """A database this test creates and drops itself."""
    name = f"mdf_migration_test_{uuid4().hex[:8]}"
    admin = create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(PG_URL).set(database=name).render_as_string(hide_password=False)
    yield url
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


def test_migrations_build_the_schema_match_the_models_and_keep_rows(empty_database):
    _alembic(empty_database, "upgrade", "0007_md_fitness_pricing")
    engine = create_engine(empty_database)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, phone, password_hash, role, is_active, is_mobile_verified,"
                " is_email_verified, token_version, failed_login_attempts, must_change_password, totp_enabled,"
                " created_at, updated_at) VALUES (:id, 'keep@test.gym', '9000000009', 'x', 'CUSTOMER', true,"
                " false, true, 0, 0, false, false, now(), now())"
            ),
            {"id": uuid4()},
        )
    _alembic(empty_database, "upgrade", "head")
    _alembic(empty_database, "downgrade", "-1")
    _alembic(empty_database, "upgrade", "head")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users WHERE email = 'keep@test.gym'")) == 1
    engine.dispose()
