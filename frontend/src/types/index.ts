export type UserRole = 'CUSTOMER' | 'STAFF' | 'OWNER'
export type MembershipStatus = 'PENDING' | 'ACTIVE' | 'EXPIRED' | 'CANCELLED' | 'SUSPENDED'
export type PaymentStatus = 'CREATED' | 'PENDING' | 'SUCCESS' | 'FAILED' | 'REFUNDED' | 'PARTIALLY_REFUNDED'
export type PaymentMethod = 'RAZORPAY' | 'CASH_AT_GYM' | 'UPI_AT_GYM'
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
  created_at: string
}

export interface AuthResponse {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: UserSummary
}

export interface Plan {
  id: string
  name: string
  slug: string
  description: string
  duration_days: number
  original_price: string | number
  offer_price: string | number | null
  effective_price: string | number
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
  duration_days: number
  original_price: string | number
  base_price: string | number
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
  online_payment_enabled: boolean
  razorpay_key_id: string | null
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
  last_login_at: string | null
  created_at: string
}
