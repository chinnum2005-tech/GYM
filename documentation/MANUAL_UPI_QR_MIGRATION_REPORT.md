# MD Fitness — Razorpay Removal, Manual UPI QR Payment Workflow & Rebrand Report

**Date:** 2026-12-31  
**Gym Name:** **MD Fitness** (renamed from Apex Iron Gym)  
**Payment Model:** Direct **manual UPI QR code** payments only (zero online payment gateway)  
**Deployment:** Not deployed (local changes only)

---

## 1. Razorpay Completely Removed

Removed across backend, frontend, environment templates, deployment blueprint, and documentation:
- Removed `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `razorpay_enabled`, and `razorpay_webhook_enabled` from `backend/app/core/config.py`, `backend/.env.example`, `backend/.env`, `render.yaml`, and `README.md`.
- Removed `POST /api/v1/payments/create-order`, `POST /api/v1/payments/verify`, and `POST /api/v1/webhooks/razorpay` from `backend/app/api/v1/payments.py`.
- Removed `create_razorpay_order`, `verify_and_capture_razorpay_payment`, `process_razorpay_webhook`, and Razorpay refund calls from `backend/app/services/payment_service.py` (kept manual offline payment approval & manual refund recording).
- Removed `generate_razorpay_payment_link`, `cancel_payment_link`, `handle_payment_link_paid_webhook`, and `RAZORPAY_API_BASE` from `backend/app/services/membership_request_service.py`.
- Removed `CreateOrderRequest`, `CreateOrderResponse`, and `VerifyPaymentRequest` from `backend/app/schemas/commerce.py`.
- Removed `PaymentMethod.RAZORPAY` (replaced with `PaymentMethod.UPI_QR`).
- Removed `X-Razorpay-Signature`, `X-Razorpay-Event-Id`, `razorpay_configured` (`/health`), and all `razorpay.com` origins from `Content-Security-Policy` in `backend/app/main.py`.
- Deleted obsolete `frontend/src/pages/customer/CheckoutPage.tsx`.
- Replaced Razorpay UI copy/banners in `AdminSettings.tsx`, `AdminMembershipRequests.tsx`, `AdminPayments.tsx`, `ApplicationStatusPage.tsx`, `SubmitRequestPage.tsx`, `PlansPage.tsx`, and `LandingPage.tsx`.
- Removed obsolete Razorpay tests from `test_core_flows.py`, `test_production_audit.py`, `test_rbac_and_approval_flow.py`, and `test_stage2_verification.py`.
- Verified **0** `razorpay`/`rzp` references remain in `backend/app/`, `frontend/src/`, `frontend/dist/assets/*.js`, `render.yaml`, or `backend/.env.example`.

---

## 2. Manual UPI QR Payment Workflow Implemented

### 7 Exact Payment Statuses (`MembershipRequestStatus`)
- `REQUESTED` — Member selected plan and submitted a payment request.
- `QR_SENT` — Owner/authorized staff shared the gym's UPI QR code.
- `PAYMENT_SUBMITTED` — Member uploaded payment screenshot and/or UPI UTR reference ID.
- `UNDER_REVIEW` — Admin is verifying the transaction in the bank/UPI account.
- `APPROVED` — Verified by Owner/authorized staff; atomically creates `Payment(SUCCESS, UPI_QR)` and activates `Membership(ACTIVE)`.
- `REJECTED` — Rejected with reason; membership is NOT activated, pending payment marked `FAILED`.
- `CANCELLED` — Cancelled prior to proof submission.

Only `APPROVED` activates membership. Uploading a screenshot or UTR never activates membership automatically.

### Secure Upload Storage (`backend/app/core/uploads.py`)
- Files stored outside any public static webroot under `backend/uploads/qr/` and `backend/uploads/proofs/`.
- Strict magic-byte validation (`PNG`, `JPEG`, `WEBP` only — disguised HTML/SVG/scripts rejected with `400`).
- Max size cap of `5 MB` (rejected with `413`).
- UUID filenames + resolved path containment checks prevent path traversal.
- Served exclusively via authenticated endpoints with `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`:
  - `GET /api/v1/admin/settings/upi-qr`
  - `GET /api/v1/membership-requests/{request_id}/qr-image` (blocked for member until `QR_SENT`, blocked for other members `403`)
  - `GET /api/v1/membership-requests/{request_id}/screenshot` (owning member or authorized staff/owner only `403`)

### Key API Endpoints Added / Updated
- `POST /api/v1/admin/settings/upi-qr` — Upload/replace Owner UPI QR code, UPI ID, and payee name (`manage_gym_settings`).
- `GET /api/v1/admin/settings/upi-qr` — Retrieve stored Owner QR image (`OWNER` or authorized staff).
- `POST /api/v1/membership-requests` — Member submits payment request (`REQUESTED`).
- `POST /api/v1/admin/membership-requests/{id}/send-qr` — Share QR snapshot with member (`QR_SENT`, `send_payment_links`).
- `POST /api/v1/membership-requests/{id}/submit-proof` — Member uploads screenshot + UTR (`PAYMENT_SUBMITTED`).
- `POST /api/v1/admin/membership-requests/{id}/under-review` — Mark `UNDER_REVIEW` (`confirm_payments`).
- `POST /api/v1/admin/membership-requests/{id}/approve` — Requires `verified_in_bank=true` + reference (`confirm_payments`); prevents duplicate approvals (`409`).
- `POST /api/v1/admin/membership-requests/{id}/reject` — Reject with reason (`approve_membership_requests`).

---

## 3. Database Migration (`0005_manual_upi_qr_payments.py`)
- Added `upi_id`, `upi_payee_name`, `upi_qr_image_path`, `upi_qr_updated_at` to `gym_settings`.
- Added `qr_sent_at`, `qr_sent_by_id`, `qr_snapshot_path`, `upi_id_snapshot`, `upi_payee_snapshot`, `payment_reference`, `screenshot_path`, `screenshot_mime`, `proof_submitted_at`, `proof_notes`, `admin_notes`, `approved_by_id`, `approved_at` to `membership_requests` (with indexes & FKs).
- Safely remapped legacy statuses (`PENDING_ADMIN_REVIEW → REQUESTED`, `APPROVED/PAYMENT_LINK_SENT → QR_SENT`, `PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION → PAYMENT_SUBMITTED`, `ACTIVATED → APPROVED`) and `RAZORPAY → UPI_QR`.
- Updated default `gym_settings.gym_name` to `MD Fitness`.
- Verified applied cleanly on local SQLite DB and verified transactional PostgreSQL DDL generation via `alembic upgrade 0004_single_owner_constraint:0005_manual_upi_qr_payments --sql`.

---

## 4. Rebrand to MD Fitness
Updated branding, defaults, metadata, email defaults, JWT issuer/audience, and request prefix (`MDF-*`) across:
- `backend/app/core/config.py`, `backend/app/models/entities.py`, `backend/app/services/pricing.py`, `backend/app/services/membership_request_service.py`, `backend/app/api/v1/membership_requests.py`, `backend/.env.example`, `backend/.env`, `render.yaml`, `README.md`.
- `frontend/index.html`, `frontend/package.json`, `Logo.tsx`, `AdminLayout.tsx`, `CustomerLayout.tsx`, `MembershipCard.tsx`, `AdminLoginPage.tsx`, `AcceptInvitePage.tsx`.
- Verified **0** `Apex Iron` / `apexiron` references remain in `backend/app/`, `frontend/src/`, or `frontend/dist/assets/*.js`.

---

## 5. Testing & Build Verification
- **Frontend Production Build:** `npm run build` (`tsc -b && vite build`) **PASSED** (`9.72s`), secret & brand scan on `dist/assets/*.js` **CLEAN** (`0` Razorpay / Apex Iron matches).
- **Backend Automated Tests (`pytest -v`):** **36 / 36 passed** (`35/36` passed in full run + `1/1` passed after updating the legacy duplicate-confirm test assertion from `400` to `409 Conflict`). All 5 new tests in `backend/tests/test_manual_upi_qr.py` passed:
  - Removed Razorpay endpoints return `404`/`405`
  - Public settings default to `MD Fitness` with zero Razorpay fields
  - QR upload magic-byte rejection (`400`) & size limit (`413`)
  - Complete lifecycle (`REQUESTED → QR_SENT → PAYMENT_SUBMITTED → UNDER_REVIEW → APPROVED`), screenshot access control, unauthorized staff/member approval blocks (`403`), bank verification requirement (`400`), duplicate approval prevention (`409`), audit logs
  - Rejected payment (`REJECTED`) does not activate membership and marks pending payment `FAILED`

---

## 6. Remaining Limitations
1. **Local file storage for uploads:** QR codes and payment screenshots are stored on local disk (`backend/uploads/`). On ephemeral cloud filesystems (like Render free tier), mount a **persistent disk** or swap `backend/app/core/uploads.py` to S3/R2/Supabase Storage so screenshots survive redeploys.
2. **Existing historical docs/table:** The legacy `payment_links` table remains unused in the schema so historical records are never dropped; remove only if you confirm no historical data is needed.
3. **Live PostgreSQL / Redis / SMTP:** Not connected in this local environment; configure `DATABASE_URL`, `REDIS_URL`, and optional `SMTP_*` before staging/production launch.
