# MD Fitness — Single-Gym Membership Management System

Full-stack web application with two separate, responsive portals (**Member Portal** and **Admin Portal**) backed by a shared **FastAPI** REST API and **PostgreSQL** database with real-time Server-Sent Events (SSE) synchronization.

## Architecture

```
Member Portal (React + TS + Tailwind) ──┐
                                        ├──▶ FastAPI Backend (/api/v1 + SSE) ──▶ PostgreSQL
Admin Portal  (React + TS + Recharts) ──┘            │
                                                     ├── Manual UPI QR Payments (Owner-Verified)
                                                     ├── PDF Receipts, Member Cards (QR), Reports
                                                     └── SMTP Email / OTP Provider Hooks + Redis
```

## Key Features Implemented

### Member Portal (`/`, `/plans`, `/login`, `/register`, `/submit-request`, `/application-status`, `/dashboard`, `/profile`, `/payments`, `/membership-card`, `/renew`, `/notifications`, `/verify/:code`)
- Dynamic dark-theme landing page with MD Fitness branding, live database plans, facilities, operating hours, contact details, and Google Maps embed.
- Registration, secure Argon2 + JWT login with refresh-token rotation, OTP mobile verification, CSPRNG password reset links, and verified contact changes.
- **Manual UPI QR Payment Workflow:** Member selects a plan → submits a **Payment Request** → Owner shares their UPI QR code → member scans & pays directly via any UPI app → uploads screenshot & UTR reference → membership activates **only after** Owner/authorized-staff verifies the actual bank/UPI transaction and approves (`REQUESTED → QR_SENT → PAYMENT_SUBMITTED → UNDER_REVIEW → APPROVED / REJECTED / CANCELLED`).
- Customer dashboard displaying active status, remaining days, start/expiry dates, recent transactions, notifications, and renewal policy notice.
- Digital membership card with opaque QR token (no PII exposed), public `/verify/:code` endpoint, and downloadable PDF card.
- Payment history table with downloadable PDF receipts.

### Admin Portal (`/admin/login`, `/admin/*`)
- Separate role-based portal (**OWNER** and **STAFF**).
- Live dashboard with 8 KPI cards and 6 Recharts visualizations (Monthly Revenue, Membership Sales, Active vs Expired, Popular Plans, Payment Methods, Registration Trends) — zero hardcoded numbers.
- Customer management (search, status/date filters, profile details, history, edit, deactivate).
- Membership plan management (create, edit, update prices, activate/deactivate, archive without deleting historical plans).
- Discount & coupon management (percentage, fixed amount, special price, validity dates, max usage & per-customer limits, min purchase).
- Payment management (filters, offline Cash/UPI confirmation with reference & staff attribution, Owner-only refunds, PDF receipt downloads).
- Membership management (search by membership number, suspend/reactivate/cancel with audit history).
- Revenue reports with date range filtering + CSV & PDF export.
- Broadcast announcements & expiry reminders, Owner-only Staff & Roles management, immutable Audit Logs, and Gym Settings (tax, renewal policy, Owner UPI QR upload & instructions).

### Database Schema (25 Tables via SQLAlchemy 2.0 + Alembic)
Includes `users`, `customer_profiles`, `admin_profiles`, `membership_plans`, `registrations`, `memberships`, `payments`, `payment_transactions`, `coupons`, `coupon_redemptions`, `notifications`, `membership_history`, `gym_settings`, `audit_logs`, `refresh_tokens`, `otp_codes`, `roles`, `permissions`, `staff_permissions`, `staff_invitations`, `membership_requests`, `payment_links`, `recovery_codes`, `password_reset_tokens`, and `contact_change_requests`.

All monetary fields use `NUMERIC(12,2)` (never floats), IDs use `UUID`, and timestamps are stored in UTC.

---

## Local Development Setup

### 1. Backend (FastAPI)

> **Note:** Configure `DATABASE_URL` in `backend/.env` with your Neon PostgreSQL connection string (or local Postgres via `docker compose up -d db redis`).

```powershell
cd backend
.\.venv\Scripts\activate      # On Linux/macOS: source .venv/bin/activate
alembic upgrade head          # Apply database migrations
python -m app.services.seed   # Idempotently seed gym settings, owner, staff, and sample plans
uvicorn app.main:app --reload --port 8000
```

Interactive API docs: **http://localhost:8000/docs**

#### Default Seeded Accounts (change immediately after first login!)
| Role | Email | Mobile | Password |
|---|---|---|---|
| **OWNER / Admin** | `owner@mdfitness.gym` | `9000000001` | `ChangeMe@Owner123!` |
| **STAFF** | `staff@mdfitness.gym` | `9000000002` | `ChangeMe@Staff123!` |

Override these via `SEED_OWNER_*` and `SEED_STAFF_*` in `backend/.env`.

### 2. Frontend (Customer + Admin Portals)

```powershell
cd frontend
npm install
npm run dev
```

- Customer Portal: **http://localhost:5173**
- Admin Portal: **http://localhost:5173/admin/login**

### 3. Automated Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Environment Variables & Integrations

Copy `backend/.env.example` to `backend/.env`:

- **Payments (Manual UPI QR Code):**
  - No online payment gateway or API keys are required. Upload the gym owner's UPI QR code inside **Admin Portal → Gym Settings**.
- **Redis (Distributed Rate Limiting):**
  - `REDIS_URL` — Required in production when `DISTRIBUTED_RATE_LIMITING=true`.
- **Email (Brevo SMTP — port 2525 with STARTTLS):**
  - `SMTP_HOST` (`smtp-relay.brevo.com`), `SMTP_PORT` (`2525`), `SMTP_USE_TLS` (`true`), `SMTP_USER`, `SMTP_KEY`, `SENDER_EMAIL`
  - `APP_URL` — Canonical frontend URL used in email verification & password reset links
- **OTP / SMS:**
  - `OTP_HMAC_SECRET` — Dedicated HMAC secret for OTP hashing
  - In development (`ENVIRONMENT=development` and `OTP_DEV_LOG_ONLY=true`), OTPs are logged and returned as a dev hint for testing. Set `OTP_DEV_LOG_ONLY=false` and configure `SMS_PROVIDER` + `SMS_API_KEY` (`fast2sms`, `msg91`, or `twilio`) to enable mobile SMS OTPs. While `SMS_PROVIDER=none`, mobile number change is hidden in the UI and blocked by the backend.
- **Security:**
  - Generate a strong `SECRET_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(64))"`
  - Set `COOKIE_SECURE=true` behind HTTPS.

---

## Production Deployment

### Option A: One-Click Render Blueprint (`render.yaml`)

1. Push this repository to GitHub (the repo already includes [render.yaml](render.yaml)).
2. Go to [dashboard.render.com](https://dashboard.render.com) → **New +** → **Blueprint** → connect your GitHub repository.
3. Render provisions:
   - **`md-fitness-api`** — FastAPI backend (Python 3.11.9, connects to your existing **Neon PostgreSQL** via `DATABASE_URL`, runs `alembic upgrade head && python -m app.services.seed && uvicorn app.main:app --host 0.0.0.0 --port $PORT`)
   - **`md-fitness-web`** — Static React + Vite frontend with SPA rewrite (`/* -> /index.html`)
4. Enter values for the prompted secret env vars on `md-fitness-api` (`DATABASE_URL`, `REDIS_URL`, `SEED_OWNER_PASSWORD`, `SEED_STAFF_PASSWORD`, `SMTP_USER`, `SMTP_KEY`, `SENDER_EMAIL`, and optional `SMS_API_KEY`).
5. If Render assigns suffixed URLs (e.g. `md-fitness-api-xxxx.onrender.com`), update:
   - `VITE_API_BASE_URL` on `md-fitness-web` → `https://<your-api-url>/api/v1` (then trigger a manual redeploy of `md-fitness-web`)
   - `FRONTEND_BASE_URL`, `APP_URL`, and `CORS_ORIGINS` on `md-fitness-api` → `https://<your-web-url>`

### Option B: Docker Compose

```bash
cp backend/.env.example backend/.env
# Edit backend/.env with PostgreSQL, REDIS_URL, SECRET_KEY, CORS_ORIGINS, and FRONTEND_BASE_URL
docker compose up -d --build
docker compose exec backend python -m app.services.seed
```

Suggested production domain layout:
- `www.yourgymdomain.com` — Customer Portal
- `admin.yourgymdomain.com` — Admin Portal (routing to `/admin`)
- `api.yourgymdomain.com` — FastAPI Backend
