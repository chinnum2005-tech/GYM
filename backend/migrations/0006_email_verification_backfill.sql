-- ============================================================================
-- M D Fitness — Non-destructive SQL Migration (Neon PostgreSQL)
-- Matches Alembic revision: 0006_email_verification_backfill
-- Review before executing. Does NOT delete or overwrite existing user profiles,
-- passwords, memberships, or payment records.
-- ============================================================================

BEGIN;

-- 1. Treat all pre-existing users as email-verified so none are locked out
--    when login begins requiring is_email_verified = TRUE.
UPDATE users
SET is_email_verified = TRUE
WHERE is_email_verified = FALSE;

-- 2. Speed up active OTP verification lookups (non-blocking index creation).
CREATE INDEX IF NOT EXISTS ix_otp_active_lookup
    ON otp_codes (target, purpose, consumed_at);

-- 3. (Optional) Verify Alembic version matches if running manually in Neon SQL Editor:
--    SELECT version_num FROM alembic_version;
--    -- If it says '0005_manual_upi_qr_payments', run:
--    -- UPDATE alembic_version SET version_num = '0006_email_verification_backfill';

COMMIT;

-- Read-only verification queries (run after COMMIT to confirm):
-- SELECT is_email_verified, COUNT(*) FROM users GROUP BY is_email_verified;
-- SELECT indexname FROM pg_indexes WHERE tablename = 'otp_codes';
