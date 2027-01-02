export type UserRole = 'CUSTOMER' | 'STAFF' | 'OWNER'
export type MembershipStatus = 'PENDING' | 'ACTIVE' | 'EXPIRED' | 'CANCELLED' | 'SUSPENDED'
export type PaymentStatus = 'CREATED' | 'PENDING' | 'SUCCESS' | 'FAILED' | 'REFUNDED' | 'PARTIALLY_REFUNDED'
export type PaymentMethod = 'UPI_QR' | 'CASH_AT_GYM' | 'UPI_AT_GYM'
export type DiscountType = 'PERCENTAGE' | 'FIXED_AMOUNT' | 'SPECIAL_PRICE'
export type RenewalPolicy = 'STACK_AFTER_EXPIRY' | 'START_ON_PAYMENT'
export type RegistrationStatus = 'DRAFT' | 'PENDING_PAYMENT' | 'COMPLETED' | 'CANCELLED'

export interface UserSummary {
  id: string
  email: string
  phone: string
  role: UserRole
  full_name: string
  designation?: string | null
  is_active: boolean
  is_mobile_verified: boolean
  is_email_verified: boolean
  profile_completed: boolean
  totp_enabled?: boolean
  must_change_password?: boolean
  permissions: string[]
  has_active_membership: boolean
  access_stage: string
  created_at: string
}

export interface AuthResponse {
  access_token?: string | null
  refresh_token?: string | null
  token_type: string
  expires_in: number
  user?: UserSummary | null
  requires_2fa?: boolean
  enrollment_required?: boolean
  challenge_token?: string | null
  requires_email_verification?: boolean
  verification_email?: string | null
  verification_expires_in_seconds?: number | null
  message?: string | null
  dev_otp_hint?: string | null
}

export interface TwoFactorEnrollResponse {
  secret: string
  otpauth_uri: string
  issuer: string
  account_email: string
}

export interface TwoFactorEnableResponse {
  message: string
  recovery_codes: string[]
  auth?: AuthResponse | null
}

export interface SessionItem {
  id: string
  user_agent?: string | null
  ip_address?: string | null
  created_at: string
  expires_at: string
  is_current: boolean
}

export interface Plan {
  id: string
  name: string
  slug: string
  category: string
  description: string
  duration_days: number
  original_price: string | number
  offer_price: string | number | null
  effective_price: string | number
  admission_fee: string | number
  total_with_admission: string | number
  discount_amount: string | number
  discount_percentage: number
  facilities: string[]
  is_featured: boolean
  is_active: boolean
  is_archived: boolean
  sort_order: number
  created_at: string
  updated_at: string
}

export interface PricingQuote {
  plan_id: string
  plan_name: string
  plan_category: string
  duration_days: number
  original_price: string | number
  base_price: string | number
  admission_fee: string | number
  plan_discount: string | number
  coupon_discount: string | number
  total_discount: string | number
  subtotal_after_discount: string | number
  tax_name: string
  tax_rate: string | number
  tax_amount: string | number
  final_amount: string | number
  applied_coupon_code: string | null
  applied_coupon_name: string | null
  coupon_error: string | null
}

export interface Coupon {
  id: string
  code: string | null
  name: string
  description: string | null
  discount_type: DiscountType
  discount_value: string | number
  applicable_plan_ids: string[]
  start_date: string
  end_date: string
  max_usage_limit: number | null
  per_customer_limit: number
  used_count: number
  min_purchase_amount: string | number
  allow_stacking: boolean
  is_auto_apply: boolean
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Registration {
  id: string
  registration_number: string
  user_id: string
  plan_id: string
  registration_type: 'NEW' | 'RENEWAL'
  full_name: string
  email: string
  phone: string
  plan_name_snapshot: string
  duration_days_snapshot: number
  original_price: string | number
  discount_amount: string | number
  tax_rate: string | number
  tax_amount: string | number
  final_amount: string | number
  coupon_code_snapshot: string | null
  status: RegistrationStatus
  notes: string | null
  created_at: string
  updated_at: string
}

export interface Payment {
  id: string
  receipt_number: string
  registration_id: string
  registration_number: string | null
  user_id: string
  customer_name: string | null
  customer_phone: string | null
  customer_email: string | null
  membership_id: string | null
  plan_name: string | null
  amount: string | number
  currency: string
  payment_method: PaymentMethod
  status: PaymentStatus
  gateway_order_id: string | null
  gateway_payment_id: string | null
  offline_reference: string | null
  internal_notes: string | null
  confirmed_by_name: string | null
  paid_at: string | null
  refund_amount: string | number
  refund_status: string
  refund_reason: string | null
  failure_reason: string | null
  instructions: string | null
  created_at: string
  updated_at: string
}

export interface MembershipHistoryItem {
  id: string
  previous_status: string | null
  new_status: string
  action: string
  note: string | null
  created_at: string
}

export interface Membership {
  id: string
  membership_number: string
  qr_code_token: string
  verification_url: string
  user_id: string
  customer_name: string | null
  customer_phone: string | null
  customer_email: string | null
  plan_id: string
  registration_id: string
  plan_name_snapshot: string
  duration_days_snapshot: number
  price_paid: string | number
  original_price_snapshot: string | number
  discount_snapshot: string | number
  start_date: string
  end_date: string
  remaining_days: number
  status: MembershipStatus
  suspended_reason: string | null
  cancelled_reason: string | null
  created_at: string
  history: MembershipHistoryItem[]
}

export interface CustomerProfile {
  id: string
  email: string
  phone: string
  full_name: string
  date_of_birth: string | null
  gender: string | null
  address: string | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  fitness_goal: string | null
  profile_completed: boolean
  is_mobile_verified: boolean
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface GymSettings {
  gym_name: string
  tagline: string
  about_text: string
  logo_url: string | null
  address: string
  city: string
  phone: string
  email: string
  website_url: string | null
  operating_hours: Record<string, string>
  google_maps_embed_url: string | null
  facilities: string[]
  upi_instructions: string
  cash_instructions: string
  renewal_policy: RenewalPolicy
  tax_enabled: boolean
  tax_name: string
  tax_rate: string | number
  allow_coupon_stacking: boolean
  currency_symbol: string
  upi_id: string | null
  upi_payee_name: string | null
  upi_qr_configured: boolean
  upi_qr_updated_at: string | null
  sms_otp_enabled?: boolean
}

export interface NotificationItem {
  id: string
  user_id: string
  title: string
  message: string
  notification_type: string
  is_read: boolean
  read_at: string | null
  created_at: string
}

export interface AuditLogItem {
  id: string
  actor_email: string | null
  actor_role: string | null
  action: string
  entity_type: string
  entity_id: string | null
  previous_value: Record<string, unknown> | null
  new_value: Record<string, unknown> | null
  ip_address: string | null
  created_at: string
}

export interface StaffMember {
  id: string
  email: string
  phone: string
  full_name: string
  designation: string
  role: UserRole
  is_active: boolean
  permissions: string[]
  last_login_at: string | null
  created_at: string
}

export interface PermissionItem {
  key: string
  label: string
  description: string
}

export type StaffInvitationStatus = 'PENDING' | 'ACCEPTED' | 'EXPIRED' | 'REVOKED'

export interface StaffInvitation {
  id: string
  email: string
  phone: string | null
  full_name: string
  designation: string
  permission_keys: string[]
  status: StaffInvitationStatus
  invited_by_email: string | null
  expires_at: string
  accepted_at: string | null
  created_at: string
  dev_invite_url?: string | null
}

export type MembershipRequestStatus =
  | 'REQUESTED'
  | 'QR_SENT'
  | 'PAYMENT_SUBMITTED'
  | 'UNDER_REVIEW'
  | 'APPROVED'
  | 'REJECTED'
  | 'CANCELLED'

export type PaymentLinkStatus = 'CREATED' | 'SENT' | 'PAID' | 'EXPIRED' | 'CANCELLED'

export interface PaymentLink {
  id: string
  membership_request_id: string
  gateway_link_id: string | null
  payment_url: string
  amount: string | number
  currency: string
  status: PaymentLinkStatus
  created_by_name: string | null
  sent_at: string | null
  expires_at: string | null
  cancelled_at: string | null
  notes: string | null
  created_at: string
}

export interface RequestPaymentSummary {
  id: string
  receipt_number: string
  amount: string | number
  payment_method: PaymentMethod
  status: PaymentStatus
  confirmation_status: string
  gateway_payment_id: string | null
  offline_reference: string | null
  verified_at: string | null
  confirmed_at: string | null
  confirmed_by_name: string | null
  paid_at: string | null
  created_at: string
}

export interface MembershipRequest {
  id: string
  request_number: string
  customer_id: string
  customer_name: string
  customer_email: string
  customer_phone: string
  plan_id: string
  plan_name_snapshot: string
  duration_days_snapshot: number
  plan_price_snapshot: string | number
  admission_fee_snapshot: string | number
  discount_snapshot: string | number
  tax_rate_snapshot: string | number
  tax_amount_snapshot: string | number
  final_amount: string | number
  coupon_code_snapshot: string | null
  status: MembershipRequestStatus
  assigned_staff_id: string | null
  assigned_staff_name: string | null
  reviewed_by_name: string | null
  reviewed_at: string | null
  rejection_reason: string | null
  notes: string | null
  qr_sent_at: string | null
  qr_sent_by_name: string | null
  has_qr_code: boolean
  upi_id: string | null
  upi_payee_name: string | null
  upi_instructions: string | null
  payment_reference: string | null
  has_screenshot: boolean
  proof_submitted_at: string | null
  proof_notes: string | null
  admin_notes: string | null
  approved_by_name: string | null
  approved_at: string | null
  payments: RequestPaymentSummary[]
  activated_membership_number: string | null
  created_at: string
  updated_at: string
}

export interface CustomerAccessStatus {
  access_stage: string
  has_active_membership: boolean
  membership_status: string
  active_membership_number: string | null
  active_plan_name: string | null
  active_expiry: string | null
  latest_request: MembershipRequest | null
  can_access_dashboard: boolean
  can_submit_request: boolean
}
