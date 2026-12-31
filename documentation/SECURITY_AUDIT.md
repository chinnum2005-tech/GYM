# Apex Iron Gym — Comprehensive Authentication, Authorization & Security Audit

**Audit Date:** 2026-12-31  
**Scope:** Full-stack backend (FastAPI + SQLAlchemy + Alembic), frontend (React + TypeScript + Vite), authentication, authorization, session lifecycle, 2FA, OTP, password recovery, payments, RBAC, and deployment security.  
**Automated Test Suite:** `25 passed, 0 failed` (`backend/tests/` — `pytest -v`, Python 3.11.9)  
**Frontend Production Build:** `tsc -b && vite build` passed (`0` TypeScript/build errors)  
**Database Schema Migration:** `0003_security_hardening` applied (`25` total normalized tables; PostgreSQL DDL compilation verified)

---

## 1. Executive Summary

A full 27-point authentication, authorization, and application security audit was performed directly against the Apex Iron Gym codebase. All critical, high, and medium code-level vulnerabilities identified were **remediated in code**, covered by **automated regression tests** in [`backend/tests/test_security_audit.py`](../backend/tests/test_security_audit.py), and verified against the running test suite.

External services that require live third-party credentials (SMS gateway HTTP provider, SMTP mail server, live Razorpay keys, managed PostgreSQL instance) are explicitly marked **`NEEDS CONFIGURATION`**. External OAuth (Item 20) is not implemented and is marked **`NOT APPLICABLE`**.

---

## 2. Full 27-Point Security Audit Summary Table

| No. | Vulnerability / Check | Severity | Status | Test Result |
|---:|---|---|---|---|
| 1 | OTP Rate Limiting (per-account, per-IP, cooldown, temporary block) | High | FIXED | PASS (`test_otp_cooldown_expiry_reuse_replacement_and_no_leak`) |
| 2 | OTP Exposure in API Responses & Logs (suppressed outside explicit dev mode) | Critical | FIXED | PASS (`test_otp_cooldown_expiry_reuse_replacement_and_no_leak`) |
| 3 | OTP Expiration, Single-Use & Replacement Invalidation | High | FIXED | PASS (`test_otp_cooldown_expiry_reuse_replacement_and_no_leak`) |
| 4 | User Enumeration Protection (login, OTP reset, CSPRNG password reset) | Medium | FIXED | PASS (`test_login_brute_force_temporary_lockout_and_audit`, `test_password_reset_link_single_use_expiry_and_session_invalidation`) |
| 5 | Login Brute-Force Protection (progressive temporary lockout, never permanent) | High | FIXED | PASS (`test_login_brute_force_temporary_lockout_and_audit`) |
| 6 | Backend Authentication Enforcement (`401` on missing/invalid auth) | Critical | FIXED | PASS (`test_jwt_validation_missing_tampered_alg_none_iss_aud_expired`) |
| 7 | JWT Secret Management (env-only, startup validation rejecting weak/default keys) | Critical | FIXED | PASS (`test_production_config_rejects_insecure_defaults`, `test_production_config_requires_owner_2fa_and_jwt_claims`) |
| 8 | JWT Signature & Claim Verification (`alg`, `sig`, `exp`, `nbf`, `iss`, `aud`, `type`, `sub`, `tv`) | Critical | FIXED | PASS (`test_jwt_validation_missing_tampered_alg_none_iss_aud_expired`) |
| 9 | Secure Token Storage (in-memory access token + HttpOnly refresh cookie; purged legacy `localStorage`) | High | FIXED | PASS (Frontend `tsc -b && vite build`; verified no `localStorage` token keys in `src/lib/api.ts`) |
| 10 | Refresh Token Rotation & Reuse Detection (revokes entire token family + bumps `token_version`) | Critical | FIXED | PASS (`test_refresh_token_rotation_reuse_detection_and_logout`) |
| 11 | Logout, Logout-All, Active Sessions & Admin Staff Session Revocation | High | FIXED | PASS (`test_refresh_token_rotation_reuse_detection_and_logout`, `test_logout_all_and_active_sessions_management`, `test_staff_deactivation_kills_live_access_token_and_blocks_login`) |
| 12 | Secure CSPRNG Password Reset (256-bit token, hashed, short expiry, rate-limited, generic response) | High | FIXED | PASS (`test_password_reset_link_single_use_expiry_and_session_invalidation`) |
| 13 | Reset Token Unpredictability & Single-Use (`secrets.token_urlsafe(32)`, SHA-256 stored) | High | FIXED | PASS (`test_password_reset_link_single_use_expiry_and_session_invalidation`) |
| 14 | Verified Email & Mobile Changes (password re-auth, Owner 2FA, verification code, notify old contact) | High | FIXED | PASS (`test_verified_contact_change_requires_password_and_code`) |
| 15 | Session Invalidation After Password Reset (all refresh tokens + `token_version` bump) | High | FIXED | PASS (`test_password_reset_link_single_use_expiry_and_session_invalidation`) |
| 16 | Owner & Staff Authorization (single `OWNER`, 18 granular DB-backed permissions, no escalation) | Critical | FIXED | PASS (`test_rbac_blocks_customer_and_staff_properly`, `test_scenarios_a_and_b_owner_invite_and_live_permission_revocation`, `test_customer_cannot_escalate_role_or_access_other_customer_data`) |
| 17 | Admin Portal Route & API Protection (`403` on unauthorized roles/permissions; single-use invites) | Critical | FIXED | PASS (`test_staff_invitation_expiry_and_single_use`, `test_customer_cannot_escalate_role_or_access_other_customer_data`) |
| 18 | Default Admin Credentials Rejected in Production (`seed.py` & `config.py` guards) | Critical | FIXED | PASS (`test_seed_refuses_default_passwords_in_production`, `test_production_config_rejects_insecure_defaults`) |
| 19 | Mandatory Two-Factor Authentication for Owner (RFC 6238 TOTP + Fernet + 10 single-use recovery codes) | Critical | FIXED | PASS (`test_owner_mandatory_2fa_enrollment_verify_and_recovery_reuse`) |
| 20 | OAuth & External Authentication Security | N/A | NOT APPLICABLE | No external OAuth provider is implemented in the codebase |
| 21 | Customer Data Isolation / IDOR Prevention | Critical | FIXED | PASS (`test_customer_cannot_escalate_role_or_access_other_customer_data`, `test_otp_verify_blocks_unauthenticated_and_cross_account`) |
| 22 | Membership Activation Security (verified payment + explicit admin confirmation, atomic tx) | Critical | FIXED | PASS (`test_scenarios_c_d_e_f_full_approval_payment_link_and_activation`) |
| 23 | Payment Security (Razorpay HMAC signature, raw webhook body, amount match, idempotency, refund guard) | Critical | FIXED | PASS (`test_razorpay_signature_and_webhook_idempotency`, `test_webhook_amount_mismatch_refund_guard_and_sha256_dedup`, `test_razorpay_order_creation_and_expired_coupon_guard`) |
| 24 | Live Staff Permission Changes (immediate effect without redeploy) | High | FIXED | PASS (`test_scenarios_a_and_b_owner_invite_and_live_permission_revocation`) |
| 25 | API & Database Security (ORM parameterized queries, validation, CSV formula sanitization, CSP, error masking) | High | FIXED | PASS (`test_admin_input_validation_csv_sanitization_and_offline_guards`, `test_postgresql_ddl_compiles_cleanly`) |
| 26 | Security Headers (`CSP`, `HSTS`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `COOP`, `X-Permitted-Cross-Domain-Policies`) | Medium | FIXED | PASS (`test_security_headers_present`) |
| 27 | Security Audit Logging (failed logins, lockouts, OTP abuse, token reuse, 2FA, contact changes — zero secrets logged) | High | FIXED | PASS (`test_login_brute_force_temporary_lockout_and_audit`, `test_otp_cooldown_expiry_reuse_replacement_and_no_leak`) |
| 28* | External SMS/OTP HTTP Delivery, SMTP Mail Server, Live Razorpay Keys & Managed PostgreSQL | High | NEEDS CONFIGURATION | Code hooks exist; live credentials required before public launch |

---

## 3. Detailed Vulnerabilities Discovered, Reproduced & Fixed

### 3.1 Unconditional OTP Logging & Timing-Unsafe Comparison
- **Severity:** Critical
- **Files / Functions:** `backend/app/services/otp_service.py` — `_dispatch_otp()`, `issue_otp()`, `verify_otp_code()`
- **Issue & Reproduction:** Previously, when no SMS provider was configured, `_dispatch_otp` logged `[OTP-DEV] Target=%s Purpose=%s Code=%s` unconditionally—even in production/testing—and `verify_otp_code` compared hashes using `!=` instead of constant-time comparison. Additionally, no resend cooldown or cross-IP per-account hourly limit existed.
- **Fix Implemented:**
  - Restricted dev logging strictly to `ENVIRONMENT == "development" and OTP_DEV_LOG_ONLY == True`, and masked targets in all logs.
  - Replaced `!=` with `hmac.compare_digest`.
  - Added DB-backed resend cooldown (`OTP_RESEND_COOLDOWN_SECONDS=60`), per-account hourly cap (`OTP_PER_ACCOUNT_MAX_PER_HOUR=5`), per-IP hourly cap (`OTP_PER_IP_MAX_PER_HOUR=20`), and temporary abuse blocking (`rate_limiter.block(...)`) audited as `OTP_ABUSE_RATE_LIMITED` / `OTP_ABUSE_MAX_ATTEMPTS`.
- **Verification:** `test_otp_cooldown_expiry_reuse_replacement_and_no_leak` verified no OTP leaks into API responses or logs, cooldown returns `429`, replaced/expired OTPs fail, and repeated brute-force attempts block temporarily.

### 3.2 Weak JWT Claim Validation & No Instant Access-Token Revocation
- **Severity:** Critical
- **Files / Functions:** `backend/app/core/security.py` — `create_access_token()`, `decode_access_token()`, `get_current_user()`; `backend/app/core/config.py`
- **Issue & Reproduction:** Access tokens lacked `iss`, `aud`, `nbf`, and `token_version` (`tv`). Previously revoked users, password-reset users, or deactivated staff could still use unexpired JWTs until natural expiry (30 min).
- **Fix Implemented:**
  - Added `JWT_ISSUER`, `JWT_AUDIENCE`, `nbf`, and `tv` (`user.token_version`) to every access token.
  - Verified exact header `alg == "HS256"`, signature, `exp`, `iat`, `sub`, `iss`, `aud`, `type == "access"`, `user.is_active`, and live `tv == user.token_version`.
  - Added `create_challenge_token` / `decode_challenge_token` for restricted 5–10 min `2fa_challenge` and `2fa_enroll` tokens that are rejected by `get_current_user`.
- **Verification:** `test_jwt_validation_missing_tampered_alg_none_iss_aud_expired` verified `401` for missing, malformed, tampered, `alg=none`, wrong-`iss`, wrong-`aud`, and expired JWTs.

### 3.3 Long-Lived Auth Tokens Stored in `localStorage`
- **Severity:** High
- **Files / Functions:** `frontend/src/lib/api.ts`, `frontend/src/context/AuthContext.tsx`, `frontend/src/pages/admin/AcceptInvitePage.tsx`
- **Issue & Reproduction:** Both `aig_access_token` and `aig_refresh_token` were stored in `localStorage`, exposing long-lived credentials to any XSS payload.
- **Fix Implemented:**
  - Moved the short-lived access token into module-level JS memory (`memoryAccessToken`).
  - Rely exclusively on the backend's `HttpOnly; SameSite; Secure` cookie for refresh tokens (`withCredentials: true`), with silent cookie refresh on page reload and CSRF `Origin` validation on cookie-authenticated `/refresh` and `/logout`.
  - Automatically purge legacy `localStorage` keys on startup and logout.
- **Verification:** `tsc -b && vite build` passed cleanly; note deployment requirement below for cross-origin Render subdomains (`COOKIE_SAMESITE=none` + `COOKIE_SECURE=true`).

### 3.4 Missing Refresh-Token Reuse Detection
- **Severity:** Critical
- **Files / Functions:** `backend/app/api/v1/auth.py` — `refresh_tokens()`; `backend/app/models/entities.py` (`RefreshToken.family_id`, `user_agent`, `ip_address`)
- **Issue & Reproduction:** Presenting an already-rotated refresh token returned `401` without revoking the rest of the rotated token family.
- **Fix Implemented:** Tracked `family_id` on refresh tokens; presenting a revoked token triggers **family-wide revocation**, increments `user.token_version`, clears the refresh cookie, and writes `REFRESH_TOKEN_REUSE_DETECTED` to `audit_logs`.
- **Verification:** `test_refresh_token_rotation_reuse_detection_and_logout` verified that replaying `rt1` invalidates both `rt2` and active access token `at2`.

### 3.5 Missing Login Brute-Force Lockout & Enumeration Leakage
- **Severity:** High
- **Files / Functions:** `backend/app/api/v1/auth.py` — `login()`, `send_otp()`, `reset_password()`
- **Issue & Reproduction:** Deactivated accounts returned a distinct `403` message, unknown accounts returned immediately without Argon2 work (timing leak), `/reset-password` returned `404` for unknown users, and repeated failed logins had no per-account temporary lockout.
- **Fix Implemented:**
  - Dummy Argon2 verification on unknown accounts.
  - Generic `401` (`"Invalid email/mobile or password."`) for unknown, wrong-password, and deactivated accounts.
  - Progressive temporary per-account lockout (`LOGIN_MAX_FAILED_ATTEMPTS=5`, `LOGIN_LOCKOUT_MINUTES=15`, capped at 60 min — never permanent).
  - Generic `200` on `/send-otp` (`PASSWORD_RESET`) and `/password-reset/request`.
  - Generic `400` on legacy `/reset-password` when account is missing.
- **Verification:** `test_login_brute_force_temporary_lockout_and_audit` passed.

### 3.6 Missing Mandatory Owner 2FA
- **Severity:** Critical
- **Files / Functions:** `backend/app/core/totp.py`, `backend/app/api/v1/auth.py` (`/2fa/enroll`, `/2fa/enable`, `/2fa/verify`, `/2fa/disable`, `/2fa/recovery-codes/regenerate`), `frontend/src/pages/admin/AdminLoginPage.tsx`
- **Issue & Reproduction:** Owner could sign into the entire Admin Console with password alone.
- **Fix Implemented:**
  - Implemented RFC 6238 TOTP (stdlib, ±1 step window, `hmac.compare_digest`) with Fernet-encrypted secrets at rest (`totp_secret_encrypted`) and 10 SHA-256-hashed single-use recovery codes (`recovery_codes`).
  - `ENFORCE_OWNER_2FA=True` is mandatory in production (rejected at startup if `False`).
  - Owner login without 2FA returns a restricted `2fa_enroll` challenge token (rejected by all protected admin APIs with `401`) until enrollment is verified; subsequent logins require `2fa_challenge` verification.
  - Owner cannot disable mandatory 2FA (`403`).
- **Verification:** `test_owner_mandatory_2fa_enrollment_verify_and_recovery_reuse` passed end-to-end.

### 3.7 Missing CSPRNG Link-Based Password Reset & Verified Contact Changes
- **Severity:** High
- **Files / Functions:** `backend/app/api/v1/auth.py` (`/password-reset/request`, `/password-reset/confirm`, `/change-password`, `/change-contact/request`, `/change-contact/confirm`), `backend/app/models/entities.py` (`PasswordResetToken`, `ContactChangeRequest`)
- **Fix Implemented:**
  - 256-bit `secrets.token_urlsafe(32)` reset tokens stored only as SHA-256 hashes, single-use, 15-min expiry, invalidates prior tokens and all active sessions upon reset, emails security alert.
  - Email/mobile changes require `current_password` (plus 2FA code for `OWNER`), send a hashed 6-digit code to the new contact, enforce 5-attempt cap + `hmac.compare_digest`, notify previous verified contact, and write `CONTACT_CHANGED` audit logs.
  - Admin updates to customer email/phone reset `is_email_verified`/`is_mobile_verified` to `False`; admin deactivation of a customer or staff revokes all active sessions immediately (`token_version += 1`).
- **Verification:** `test_password_reset_link_single_use_expiry_and_session_invalidation` and `test_verified_contact_change_requires_password_and_code` passed.

### 3.8 Missing Content-Security-Policy & Hardening Headers
- **Severity:** Medium
- **Files / Functions:** `backend/app/main.py` — `security_headers_middleware`
- **Fix Implemented:** Added `Content-Security-Policy` (scoped to `'self'`, Razorpay checkout/API, Google Fonts, Google Maps iframe, Unsplash imagery, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`), `X-Permitted-Cross-Domain-Policies: none`, and `Cross-Origin-Opener-Policy: same-origin-allow-popups` alongside existing `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, and production `Strict-Transport-Security`.
- **Verification:** `test_security_headers_present` passed.

---

## 4. Automated Test Execution Results

Executed command:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
Result: **`25 passed, 1 warning in 12.06s`** (warning is upstream `starlette.testclient` deprecation notice for `httpx`).

- `tests/test_core_flows.py` — 3/3 PASSED
- `tests/test_production_audit.py` — 7/7 PASSED (updated table count check to `25` and explicit `ENFORCE_OWNER_2FA=True` prod config test)
- `tests/test_rbac_and_approval_flow.py` — 2/2 PASSED
- `tests/test_security_audit.py` — 13/13 PASSED

Frontend build:
```powershell
cd frontend
npm run build
```
Result: **`tsc -b && vite build` exited 0** (`✓ built in 4.30s`).

---

## 5. Required Production Environment Variables

```env
ENVIRONMENT=production
DEBUG=false
ENABLE_API_DOCS=false
SECRET_KEY=<generate 64+ random bytes via secrets.token_urlsafe(64)>
JWT_ISSUER=apex-iron-gym-api
JWT_AUDIENCE=apex-iron-gym-clients
ENFORCE_OWNER_2FA=true
REQUIRE_STAFF_2FA=false
COOKIE_SECURE=true
COOKIE_SAMESITE=none   # Use 'lax' if API and frontend share the same root domain
DATABASE_URL=postgresql+psycopg2://<user>:<password>@<host>:5432/<db>
CORS_ORIGINS=https://www.yourgymdomain.com,https://admin.yourgymdomain.com
FRONTEND_BASE_URL=https://www.yourgymdomain.com
OTP_DEV_LOG_ONLY=false
OTP_EXPIRE_MINUTES=5
OTP_RESEND_COOLDOWN_SECONDS=60
OTP_PER_ACCOUNT_MAX_PER_HOUR=5
OTP_PER_IP_MAX_PER_HOUR=20
LOGIN_MAX_FAILED_ATTEMPTS=5
LOGIN_LOCKOUT_MINUTES=15
PASSWORD_RESET_EXPIRE_MINUTES=15
RAZORPAY_KEY_ID=<rzp_live_...>
RAZORPAY_KEY_SECRET=<live_secret>
RAZORPAY_WEBHOOK_SECRET=<live_webhook_secret>
SMS_PROVIDER=<msg91|twilio|fast2sms>
SMS_API_KEY=<live_sms_api_key>
SMS_SENDER_ID=<sender_id>
SMTP_HOST=<smtp_host>
SMTP_PORT=587
SMTP_USERNAME=<smtp_user>
SMTP_PASSWORD=<smtp_password>
SMTP_FROM_EMAIL=noreply@yourgymdomain.com
SMTP_USE_TLS=true
SEED_OWNER_EMAIL=owner@yourgymdomain.com
SEED_OWNER_PHONE=<owner_phone>
SEED_OWNER_PASSWORD=<strong unique password >= 12 chars; rotate after first login>
```

---

## 6. Recommended Deployment Security Configuration & Remaining Blockers

### Deployment Configuration (Render / Cloud)
1. **TLS/HTTPS:** Enforce HTTPS across `www.`, `admin.`, and `api.` domains (`Strict-Transport-Security` activates automatically when `ENVIRONMENT=production`).
2. **Cookies:** Prefer a shared parent domain (e.g., `api.yourgymdomain.com` + `www.yourgymdomain.com`) with `COOKIE_SAMESITE=lax` and `COOKIE_SECURE=true`. If hosted on separate `*.onrender.com` origins, use `COOKIE_SAMESITE=none` and `COOKIE_SECURE=true`, and verify browser third-party cookie behavior (or proxy `/api` through the frontend origin).
3. **Migrations & Seeding:** Run `alembic upgrade head` against managed PostgreSQL before starting Gunicorn/Uvicorn workers, then run `python -m app.services.seed` once with a strong `SEED_OWNER_PASSWORD`.
4. **Backups:** Schedule `scripts/backup_postgres.sh` (or enable managed PostgreSQL daily snapshots + point-in-time recovery).
5. **Distributed Rate Limiting:** Current `SlidingWindowRateLimiter` is in-memory per process; switch to Redis-backed rate limiting if scaling to multiple backend worker instances.

### Remaining External Production Blockers (Cannot Be Completed Without Live Credentials)
1. **Managed PostgreSQL:** Local testing used SQLite + PostgreSQL DDL compilation checks; execute `alembic upgrade head` and smoke tests on the live PostgreSQL instance before launch.
2. **Razorpay Live Keys & Webhook Registration:** Configure `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`, and register `https://api.<domain>/api/v1/webhooks/razorpay` for `payment.captured`, `payment.failed`, `payment_link.paid`, and `refund.processed`.
3. **SMS/OTP Gateway Wiring:** `otp_service.py` safely suppresses OTP logs in non-dev environments, but outbound HTTP dispatch to MSG91/Twilio/Fast2SMS requires selecting a provider and adding live API credentials.
4. **SMTP Email Delivery:** Password reset links, staff invitations, payment links, and security alerts require live SMTP credentials.
5. **Single-Command First-Time Owner 2FA Enrollment:** After initial production deploy, sign in at `/admin/login` with `SEED_OWNER_EMAIL` / `SEED_OWNER_PASSWORD` to immediately complete mandatory TOTP enrollment and store the 10 recovery codes offline.

---

## 7. Second-Stage Production Readiness Verification (2026-12-31)

A second-stage verification pass was executed against the updated codebase, configuration, migrations, backup script, and test suite. **This application is NOT yet cleared for full live production launch** until the live PostgreSQL, Redis, Razorpay, SMTP, and SMS checks below are executed against real staging/production services.

### 7.1 Findings Fixed During Second-Stage Verification
1. **Cross-Site Render Cookie Misconfiguration (`render.yaml`):** `apex-iron-web.onrender.com` and `apex-iron-api.onrender.com` are cross-site origins; `COOKIE_SAMESITE` defaulted to `lax` and was missing from `render.yaml`, which would break HttpOnly refresh cookies in production. Fixed by adding `COOKIE_SAMESITE: "none"`, `ENFORCE_OWNER_2FA: "true"`, `JWT_ISSUER`, `JWT_AUDIENCE`, `REDIS_URL`, and a warning comment on free Postgres expiry.
2. **Missing Startup Rejection of Default Seed Passwords & Insecure SameSite (`backend/app/core/config.py`):** Added production `model_validator` rules rejecting `SEED_OWNER_PASSWORD` / `SEED_STAFF_PASSWORD` defaults (and owner password < 12 chars), plus rejecting `COOKIE_SAMESITE='none'` without `COOKIE_SECURE=true`.
3. **In-Memory-Only Rate Limiter (`backend/app/core/rate_limit.py`, `backend/requirements.txt`):** Implemented optional **Redis distributed sliding-window rate limiting and temporary abuse blocking** keyed off `REDIS_URL`, with `redis>=5.0.0,<6.0.0` installed (`redis-py 5.3.1`) and graceful in-memory fallback when `REDIS_URL` is unset or unreachable.
4. **Webhook Path Correction (`documentation/SECURITY_AUDIT.md`):** Corrected the documented Razorpay webhook path from `/api/v1/payments/webhooks/razorpay` to the actual route **`/api/v1/webhooks/razorpay`** (`backend/app/api/v1/payments.py`).

### 7.2 Verification Matrix (12 Checks)

| Check | Status | Actual Evidence |
|---|---|---|
| 1. Live PostgreSQL application run | BLOCKED (No local PG/Docker) | `psql`/`postgres`/`pg_dump` not installed; Docker Desktop daemon stopped; WSL2 lacks postgres & passwordless sudo |
| 2. Clean Alembic migration (`base → head`) | PARTIAL PASS | Clean SQLite DB upgraded `base → 581e0a44079c → 0002_rbap_and_requests → 0003_security_hardening` + seeded (`26` tables incl. `alembic_version`, `1` OWNER, `18` perms, `4` plans). Offline `alembic upgrade head --sql` compiled cleanly under `PostgresqlImpl` (`Exit: 0`) with verified enum `VARCHAR` lengths. Live PostgreSQL execution still pending. |
| 3. Full backend pytest suite against PostgreSQL | BLOCKED (SQLite only) | `30 passed, 0 failed` in `19.44s` against isolated SQLite in-memory DBs; PostgreSQL run pending live PG instance. |
| 4. Distributed rate limiting (Redis) | FIXED / AWAITING LIVE REDIS | Redis sliding-window + block implemented (`rate_limit.py`), tested with mocked Redis & unreachable-Redis fallback (`test_redis_rate_limiter_distributed_window_and_blocking`, `test_redis_rate_limiter_falls_back_to_memory_when_unreachable`). Live Redis verification pending `REDIS_URL`. |
| 5. Owner 2FA enrollment, login, recovery & session revocation | VERIFIED (Automated) | `test_owner_mandatory_2fa_enrollment_verify_and_recovery_reuse`, `test_logout_all_and_active_sessions_management`, `test_refresh_token_rotation_reuse_detection_and_logout` passed. |
| 6. Staff invitation, granular permissions & instant revocation | VERIFIED (Automated) | `test_scenarios_a_and_b_owner_invite_and_live_permission_revocation`, `test_staff_invitation_expiry_and_single_use`, `test_staff_deactivation_kills_live_access_token_and_blocks_login` passed. |
| 7. Customer data isolation & unauthorized API access | VERIFIED (Automated) | `test_customer_cannot_escalate_role_or_access_other_customer_data`, `test_otp_verify_blocks_unauthenticated_and_cross_account`, `test_rbac_blocks_customer_and_staff_properly` passed. |
| 8. Production cookie, CSRF, CORS & security headers | VERIFIED (Automated) | `test_cookie_attributes_csrf_origin_blocking_and_cors` (`HttpOnly`, `Secure`, `SameSite=none`, `Path=/api/v1/auth`, `403` on untrusted `Origin`, CORS preflight) and `test_security_headers_present` passed. |
| 9. Razorpay payment links, webhooks, verification & refunds | VERIFIED (Mocked) / AWAITING LIVE TEST KEYS | `test_razorpay_payment_link_requires_verified_webhook_and_admin_confirm`, `test_webhook_amount_mismatch_refund_guard_and_sha256_dedup`, `test_razorpay_order_creation_and_expired_coupon_guard` passed. Live Razorpay test-mode HTTPS calls require `rzp_test_...` credentials. |
| 10. Activation requires verified payment + admin confirmation | VERIFIED (Automated) | Confirmed customer dashboard remains `403` even after valid `payment_link.paid` webhook until authorized admin confirms payment. |
| 11. Database backup & recovery procedure | PARTIAL / AWAITING LIVE PG | `scripts/backup_postgres.sh` passed `bash -n` syntax check in WSL2. Live `pg_dump` + restore drill requires an active PostgreSQL database. |
| 12. No development credentials/secrets can reach production | VERIFIED (Code & Config) | `git ls-files` tracks zero `.env`/`.db`/`.key`/`.pem` files; `Settings.enforce_production_security()` rejects default `SECRET_KEY`, `SEED_OWNER_PASSWORD`, `SEED_STAFF_PASSWORD`, `OTP_DEV_LOG_ONLY=true`, `DEBUG=true`, `COOKIE_SECURE=false`, `COOKIE_SAMESITE=none` without `Secure`, `ENFORCE_OWNER_2FA=false`, SQLite, and wildcard CORS. |

### 7.3 Commands to Execute Once Docker / Staging PostgreSQL & Redis Are Available
```bash
# 1. Start PostgreSQL 16 & Redis 7 (after starting Docker Desktop)
docker compose up -d db
docker run -d --name apex-redis -p 6379:6379 redis:7-alpine

# 2. Clean migration + seed + full pytest suite against PostgreSQL
cd backend
export DATABASE_URL="postgresql+psycopg2://gym_user:gym_pass@127.0.0.1:5432/gym_db"
export REDIS_URL="redis://127.0.0.1:6379/0"
alembic upgrade head
python -m app.services.seed
python -m pytest -v

# 3. Backup & restore drill
DATABASE_URL="$DATABASE_URL" ./scripts/backup_postgres.sh
gunzip -c backups/apex_iron_*.sql.gz | psql "$DATABASE_URL_RESTORE_TEST"
```

---

## 8. Final Stage-2 Hardening Review (10 Concerns Addressed)

| # | Requirement | Status | Evidence / Notes |
|---:|---|---|---|
| 1 | Redis mandatory in production when distributed rate limiting enabled | FIXED & TESTED (Config) | Added `DISTRIBUTED_RATE_LIMITING=true` default (`config.py`, `render.yaml`); startup rejects missing/invalid `REDIS_URL` (`redis://` / `rediss://`). Live Redis integration still pending. |
| 2 | No silent in-memory fallback in production when Redis is down | FIXED & TESTED (Unit/API) | `SlidingWindowRateLimiter` fails closed with **HTTP 503** on `check`, `check_blocked`, and `block` whenever `ENVIRONMENT=production` and `DISTRIBUTED_RATE_LIMITING=true` (`test_production_redis_unavailable_fails_closed_no_memory_fallback`). |
| 3 | Health check for Redis connectivity | FIXED & TESTED | `GET /health` pings both PostgreSQL (`SELECT 1`) and Redis (`rate_limiter.ping()`); returns `503` degraded JSON if DB or required Redis is unreachable, never exposing `REDIS_URL` or credentials. |
| 4 | Multi-worker shared rate-limit counters & abuse blocks | VERIFIED (Simulated) / PENDING LIVE REDIS | `test_multiple_workers_share_rate_limits_and_blocks` proved two separate `SlidingWindowRateLimiter` instances sharing a Redis-protocol store enforce shared `429` limits and abuse blocks. Live multi-worker test against real Redis server still pending. |
| 5 | Database-level single `OWNER` enforcement | FIXED & TESTED | Added partial unique index `uq_users_single_owner` (`UNIQUE (role) WHERE role = 'OWNER'`) in `entities.py` and migration `0004_single_owner_constraint.py`. Direct DB insert of a 2nd `OWNER` raises `IntegrityError` (`test_database_enforces_single_owner_account`). PostgreSQL DDL verified offline. |
| 6 | Production cookie settings across deployed domains | CONFIGURED / PENDING LIVE DEPLOY | `render.yaml` sets `COOKIE_SECURE=true` and `COOKIE_SAMESITE=none` for cross-site `*.onrender.com` origins; exact `Origin` + `Access-Control-Allow-Credentials: true` enforced. **Recommendation:** Move to same-root custom subdomains (`www.` + `api.`) with `COOKIE_SAMESITE=lax` to avoid browser third-party cookie restrictions. |
| 7 | CSRF review for all cookie-authenticated endpoints | FIXED & TESTED | Audited all `request.cookies` usages (`POST /auth/refresh`, `POST /auth/logout`, `GET /auth/sessions` which requires Bearer JWT). `_check_cookie_csrf_origin` validates `Origin`, falls back to `Referer` origin, and in production requires `X-Requested-With: XMLHttpRequest` if both are absent (`frontend/src/lib/api.ts` sends header; CORS allows it). `test_csrf_referer_and_missing_headers_blocked_in_production` passed. |
| 8 | Cross-instance owner session revocation | VERIFIED (DB-Backed) | `token_version` and `refresh_tokens.revoked_at` live in the shared database (not worker memory); `test_cross_instance_owner_session_revocation` confirmed `logout-all` revokes access JWT and refresh token when checked from a brand-new SQLAlchemy session. |
| 9 | Production-safe database migrations | VERIFIED (Offline + Clean SQLite) | Migrations `0002`, `0003`, and `0004` use non-destructive `ADD COLUMN` with `server_default`s for NOT NULL fields, include `downgrade()` paths, and `0004` aborts cleanly with an explicit error if duplicate `OWNER` rows exist rather than corrupting data. Live PostgreSQL run still pending. |
| 10 | No secrets exposed in logs, API responses, or frontend bundle | VERIFIED | Checked backend `logger.*` calls (OTP dev logs strictly gated to `development` + `OTP_DEV_LOG_ONLY`; `/health` never returns URLs/secrets). Rebuilt `frontend/dist/assets/*.js` and scanned: matched only instructional UI text in `AdminSettings.tsx` naming env vars, with zero actual secret values. |

### Production Verification Status (Explicit)
- **Automated Regression Suite:** `35 passed, 0 failed` (`40.60s`, SQLite + simulated Redis/Razorpay).
- **Frontend Build:** `tsc -b && vite build` exited `0` (`10.93s`).
- **PostgreSQL integration:** **NOT production-verified** (pending live PostgreSQL instance).
- **Redis integration:** **NOT production-verified** (pending live Redis server + multi-worker run).
- **Razorpay gateway integration:** **NOT production-verified** (pending live `rzp_test_...` / `rzp_live_...` API + webhook round-trip).
