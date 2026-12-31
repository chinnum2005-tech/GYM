import React, { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Building2, CheckCircle2, CreditCard, ShieldCheck, Smartphone, Tag } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { usePublicPlans, usePublicSettings } from '../../lib/hooks'
import { useToast } from '../../context/ToastContext'
import { formatINR } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, StatusBadge } from '../../components/ui'
import type { Payment, PaymentMethod, PricingQuote, Registration } from '../../types'

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => { open: () => void }
  }
}

function loadRazorpayScript(): Promise<boolean> {
  return new Promise((resolve) => {
    if (window.Razorpay) return resolve(true)
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.onload = () => resolve(true)
    script.onerror = () => resolve(false)
    document.body.appendChild(script)
  })
}

export const CheckoutPage: React.FC = () => {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const qc = useQueryClient()
  const { user, isAuthenticated, isCustomer } = useAuth()
  const { data: plans, isLoading: plansLoading } = usePublicPlans()
  const { data: gym } = usePublicSettings()

  const planId = params.get('planId') || plans?.[0]?.id || ''
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [couponInput, setCouponInput] = useState('')
  const [appliedCode, setAppliedCode] = useState('')
  const [method, setMethod] = useState<PaymentMethod>('UPI_AT_GYM')
  const [methodInitialized, setMethodInitialized] = useState(false)
  const [notes, setNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [resultPayment, setResultPayment] = useState<Payment | null>(null)

  useEffect(() => {
    if (user) {
      setFullName(user.full_name)
      setEmail(user.email)
      setPhone(user.phone)
    }
  }, [user])

  useEffect(() => {
    if (gym && !methodInitialized) {
      setMethod(gym.online_payment_enabled ? 'RAZORPAY' : 'UPI_AT_GYM')
      setMethodInitialized(true)
    } else if (gym && !gym.online_payment_enabled && method === 'RAZORPAY') {
      setMethod('UPI_AT_GYM')
    }
  }, [gym, method, methodInitialized])

  const { data: quote, isFetching: quoteLoading } = useQuery({
    queryKey: ['quote', planId, appliedCode],
    enabled: !!planId,
    queryFn: async () =>
      (
        await api.post<PricingQuote>('/plans/quote', {
          plan_id: planId,
          coupon_code: appliedCode || undefined,
        })
      ).data,
  })

  if (!isAuthenticated || !isCustomer) {
    return (
      <div className="max-w-lg mx-auto px-4 py-20 text-center space-y-5">
        <Card className="p-8 space-y-4">
          <h1 className="text-2xl font-display font-bold text-white">Sign in to complete checkout</h1>
          <p className="text-sm text-muted">
            Register or log in with your customer account first so your membership and receipts stay linked to you.
          </p>
          <div className="flex gap-3 justify-center pt-2">
            <Link to={`/login?redirect=${encodeURIComponent(`/checkout?planId=${planId}`)}`}>
              <Button variant="secondary">Log In</Button>
            </Link>
            <Link to={`/register?redirect=${encodeURIComponent(`/checkout?planId=${planId}`)}`}>
              <Button>Register Now</Button>
            </Link>
          </div>
        </Card>
      </div>
    )
  }

  if (plansLoading || !planId) return <LoadingScreen label="Preparing checkout..." />

  const handleCheckout = async (e: React.FormEvent) => {
    e.preventDefault()
    setSubmitting(true)
    try {
      // Step 1: Create authoritative registration snapshot on backend
      const { data: reg } = await api.post<Registration>('/registrations', {
        plan_id: planId,
        full_name: fullName,
        email,
        phone,
        coupon_code: appliedCode || undefined,
      })

      if (method === 'RAZORPAY') {
        // Step 2A: Create Razorpay order on backend
        const { data: order } = await api.post('/payments/create-order', {
          registration_id: reg.id,
          idempotency_key: `reg:${reg.id}`,
        })
        const ok = await loadRazorpayScript()
        if (!ok || !window.Razorpay) {
          throw new Error('Failed to load Razorpay Checkout SDK.')
        }

        const rzp = new window.Razorpay({
          key: order.razorpay_key_id,
          amount: order.amount_paise,
          currency: order.currency,
          name: gym?.gym_name || 'Apex Iron Gym',
          description: `${order.plan_name} Membership`,
          order_id: order.razorpay_order_id,
          prefill: {
            name: order.customer_name,
            email: order.customer_email,
            contact: order.customer_phone,
          },
          theme: { color: '#C6FF3D' },
          modal: {
            ondismiss: () => {
              toast.info('Payment window closed. Your registration was not activated.')
            },
          },
          handler: async (response: {
            razorpay_order_id: string
            razorpay_payment_id: string
            razorpay_signature: string
          }) => {
            try {
              const { data: verified } = await api.post<Payment>('/payments/verify', {
                payment_id: order.payment_id,
                razorpay_order_id: response.razorpay_order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature,
              })
              toast.success('Payment verified! Your membership is now active.')
              qc.invalidateQueries({ queryKey: ['my-memberships'] })
              qc.invalidateQueries({ queryKey: ['my-payments'] })
              setResultPayment(verified)
            } catch (err) {
              toast.error(extractErrorMessage(err, 'Payment verification failed.'))
            }
          },
        })
        rzp.open()
      } else {
        // Step 2B: Offline payment request (pending admin confirmation)
        const { data: pay } = await api.post<Payment>('/payments/offline-request', {
          registration_id: reg.id,
          payment_method: method,
          notes: notes || undefined,
        })
        toast.info('Registration saved! Complete payment at the gym desk for activation.')
        qc.invalidateQueries({ queryKey: ['my-payments'] })
        setResultPayment(pay)
      }
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  if (resultPayment) {
    const isSuccess = resultPayment.status === 'SUCCESS'
    return (
      <div className="max-w-xl mx-auto px-4 py-16">
        <Card className="p-8 text-center space-y-5">
          <div
            className={`h-14 w-14 mx-auto rounded-2xl flex items-center justify-center ${
              isSuccess ? 'bg-emerald-500/15 text-emerald-400' : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            <CheckCircle2 className="h-7 w-7" />
          </div>
          <div>
            <h1 className="text-2xl font-display font-bold text-white">
              {isSuccess ? 'Membership Activated!' : 'Payment Pending Confirmation'}
            </h1>
            <p className="text-sm text-muted mt-1.5">
              {isSuccess
                ? 'Your online payment has been verified securely and your digital membership card is ready.'
                : 'Your registration is saved. Your membership will activate automatically once our gym staff confirms payment.'}
            </p>
          </div>
          <div className="p-4 rounded-xl bg-obsidian border border-line text-left text-sm space-y-2">
            <div className="flex justify-between"><span className="text-muted">Receipt #</span><span className="font-mono">{resultPayment.receipt_number}</span></div>
            <div className="flex justify-between"><span className="text-muted">Registration #</span><span className="font-mono">{resultPayment.registration_number}</span></div>
            <div className="flex justify-between"><span className="text-muted">Plan</span><span>{resultPayment.plan_name}</span></div>
            <div className="flex justify-between"><span className="text-muted">Amount</span><span className="font-bold text-accent">{formatINR(resultPayment.amount)}</span></div>
            <div className="flex justify-between items-center"><span className="text-muted">Status</span><StatusBadge status={resultPayment.status} /></div>
          </div>
          {!isSuccess && resultPayment.instructions && (
            <p className="text-xs text-amber-200 bg-amber-500/10 border border-amber-500/25 rounded-xl p-3 text-left">
              {resultPayment.instructions}
            </p>
          )}
          <div className="flex flex-wrap gap-3 justify-center pt-2">
            <Button onClick={() => navigate('/dashboard')}>Go to Dashboard</Button>
            {isSuccess && (
              <Button variant="secondary" onClick={() => navigate('/membership-card')}>
                View Member Card
              </Button>
            )}
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-12 space-y-6">
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Secure Checkout</p>
        <h1 className="text-3xl font-display font-bold text-white mt-1">Complete Your Registration</h1>
      </div>

      <form onSubmit={handleCheckout} className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-3 space-y-5">
          <Card className="p-6 space-y-4">
            <h2 className="text-base font-display font-semibold text-white">1. Basic Details</h2>
            <Input label="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input label="Mobile Number" value={phone} onChange={(e) => setPhone(e.target.value)} required />
              <Input label="Email Address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
          </Card>

          <Card className="p-6 space-y-4">
            <h2 className="text-base font-display font-semibold text-white">2. Apply Coupon Code</h2>
            <div className="flex gap-2">
              <div className="relative flex-1">
                <Tag className="h-4 w-4 text-muted absolute left-3.5 top-3" />
                <input
                  className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-3 py-2.5 text-sm text-white uppercase placeholder:normal-case placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
                  placeholder="Enter coupon code (optional)"
                  value={couponInput}
                  onChange={(e) => setCouponInput(e.target.value)}
                />
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setAppliedCode(couponInput.trim().toUpperCase())}
              >
                Apply
              </Button>
            </div>
            {quote?.coupon_error && <p className="text-xs text-red-400">{quote.coupon_error}</p>}
            {quote?.applied_coupon_code && (
              <p className="text-xs text-emerald-400">
                Applied <strong>{quote.applied_coupon_code}</strong> ({quote.applied_coupon_name}) — saving{' '}
                {formatINR(quote.coupon_discount)}.
              </p>
            )}
          </Card>

          <Card className="p-6 space-y-4">
            <h2 className="text-base font-display font-semibold text-white">3. Choose Payment Method</h2>
            <div className="space-y-3">
              <label
                className={`flex items-start gap-3 p-4 rounded-xl border cursor-pointer transition-colors ${
                  method === 'RAZORPAY' ? 'border-accent bg-accent/5' : 'border-line bg-obsidian'
                } ${!gym?.online_payment_enabled ? 'opacity-50' : ''}`}
              >
                <input
                  type="radio"
                  name="method"
                  checked={method === 'RAZORPAY'}
                  disabled={!gym?.online_payment_enabled}
                  onChange={() => setMethod('RAZORPAY')}
                  className="mt-1 accent-accent"
                />
                <div className="flex-1">
                  <div className="flex items-center gap-2 font-semibold text-sm text-white">
                    <CreditCard className="h-4 w-4 text-accent" /> Online Payment (Razorpay)
                  </div>
                  <p className="text-xs text-muted mt-0.5">
                    {gym?.online_payment_enabled
                      ? 'UPI, Credit/Debit Cards, Net Banking. Instant verified activation.'
                      : 'Currently unavailable — configure Razorpay keys in backend/.env to enable.'}
                  </p>
                </div>
              </label>

              <label
                className={`flex items-start gap-3 p-4 rounded-xl border cursor-pointer transition-colors ${
                  method === 'UPI_AT_GYM' ? 'border-accent bg-accent/5' : 'border-line bg-obsidian'
                }`}
              >
                <input
                  type="radio"
                  name="method"
                  checked={method === 'UPI_AT_GYM'}
                  onChange={() => setMethod('UPI_AT_GYM')}
                  className="mt-1 accent-accent"
                />
                <div>
                  <div className="flex items-center gap-2 font-semibold text-sm text-white">
                    <Smartphone className="h-4 w-4 text-accent" /> UPI at Gym (Pay at Desk)
                  </div>
                  <p className="text-xs text-muted mt-0.5">Activates once staff confirms receipt in the merchant account.</p>
                </div>
              </label>

              <label
                className={`flex items-start gap-3 p-4 rounded-xl border cursor-pointer transition-colors ${
                  method === 'CASH_AT_GYM' ? 'border-accent bg-accent/5' : 'border-line bg-obsidian'
                }`}
              >
                <input
                  type="radio"
                  name="method"
                  checked={method === 'CASH_AT_GYM'}
                  onChange={() => setMethod('CASH_AT_GYM')}
                  className="mt-1 accent-accent"
                />
                <div>
                  <div className="flex items-center gap-2 font-semibold text-sm text-white">
                    <Building2 className="h-4 w-4 text-accent" /> Cash at Gym
                  </div>
                  <p className="text-xs text-muted mt-0.5">Pay cash at reception using your registration number.</p>
                </div>
              </label>
            </div>
            {method !== 'RAZORPAY' && (
              <Input
                label="Note for Front Desk (Optional)"
                placeholder="e.g. Will visit tomorrow evening"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            )}
          </Card>
        </div>

        <div className="lg:col-span-2">
          <Card className="p-6 sticky top-24 space-y-5">
            <h2 className="text-base font-display font-semibold text-white">Order Summary</h2>
            {quoteLoading || !quote ? (
              <LoadingScreen label="Calculating live price..." />
            ) : (
              <div className="space-y-3 text-sm">
                <div className="pb-3 border-b border-line">
                  <p className="text-lg font-display font-bold text-white">{quote.plan_name}</p>
                  <p className="text-xs text-muted">{quote.duration_days} Days Validity</p>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Original Price</span>
                  <span className="tabular-nums">{formatINR(quote.original_price)}</span>
                </div>
                {Number(quote.total_discount) > 0 && (
                  <div className="flex justify-between text-emerald-400">
                    <span>Discount</span>
                    <span className="tabular-nums">- {formatINR(quote.total_discount)}</span>
                  </div>
                )}
                {Number(quote.tax_amount) > 0 && (
                  <div className="flex justify-between">
                    <span className="text-muted">{quote.tax_name} ({quote.tax_rate}%)</span>
                    <span className="tabular-nums">{formatINR(quote.tax_amount)}</span>
                  </div>
                )}
                <div className="pt-3 border-t border-line flex justify-between items-baseline">
                  <span className="font-semibold text-white">Payable Amount</span>
                  <span className="text-2xl font-display font-bold text-accent tabular-nums">
                    {formatINR(quote.final_amount)}
                  </span>
                </div>
              </div>
            )}

            <Button type="submit" size="lg" className="w-full" loading={submitting} disabled={!quote}>
              {method === 'RAZORPAY' ? 'Pay Securely Now' : 'Confirm Registration (Pay at Gym)'}
            </Button>

            <div className="flex items-start gap-2 text-[11px] text-muted">
              <ShieldCheck className="h-4 w-4 text-accent shrink-0 mt-0.5" />
              <span>
                Final payable amount is calculated and verified strictly by our backend server. Memberships activate only after verified payment confirmation.
              </span>
            </div>
          </Card>
        </div>
      </form>
    </div>
  )
}
