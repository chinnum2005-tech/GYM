"""Canonical permission keys and role definitions for granular RBAC."""

PERMISSION_DEFINITIONS: list[tuple[str, str, str]] = [
    ("view_dashboard", "View Dashboard", "View permitted dashboard information and metrics"),
    ("view_customers", "View Customers", "View customer profiles and history"),
    ("manage_customers", "Manage Customers", "Edit permitted customer information"),
    ("view_membership_requests", "View Membership Requests", "View customer membership applications"),
    ("approve_membership_requests", "Approve Membership Requests", "Approve, reject, or assign membership requests"),
    ("view_payments", "View Payments", "View payment requests, screenshots, and receipts"),
    ("send_payment_links", "Send UPI QR Codes", "Upload/share the owner's UPI QR code with members for payment"),
    ("confirm_payments", "Approve Payments", "Verify bank/UPI transactions, approve or reject payments, and activate memberships"),
    ("manage_memberships", "Manage Memberships", "Activate, suspend, reactivate, or cancel memberships"),
    ("view_membership_plans", "View Membership Plans", "View active, inactive, and archived membership plans"),
    ("manage_membership_plans", "Manage Membership Plans", "Create, edit, update prices, and archive plans"),
    ("manage_discounts", "Manage Discounts", "Create and edit coupons and discounts"),
    ("view_reports", "View Reports", "Access revenue and membership analytics reports"),
    ("export_reports", "Export Reports", "Download CSV and PDF reports"),
    ("send_notifications", "Send Notifications", "Send customer announcements and reminders"),
    ("view_audit_logs", "View Audit Logs", "View administrative activity audit trail"),
    ("manage_staff", "Manage Staff", "Invite, edit permissions, deactivate, or remove staff accounts"),
    ("manage_gym_settings", "Manage Gym Settings", "Update gym branding, tax, renewal, and payment settings"),
]

ALL_PERMISSION_KEYS: set[str] = {key for key, _, _ in PERMISSION_DEFINITIONS}

ROLE_DEFINITIONS: list[tuple[str, str]] = [
    ("OWNER", "Single dedicated super administrator with unrestricted system authority"),
    ("STAFF", "Authorized gym personnel restricted to explicitly granted permissions"),
    ("CUSTOMER", "Gym applicant or active member with two-stage access control"),
]

# Strictly owner-only permissions (cannot be delegated to STAFF unless explicitly granted,
# and OWNER/STAFF escalation safeguards remain enforced at the endpoint level).
OWNER_ONLY_PROTECTED_KEYS: set[str] = {"manage_staff"}
