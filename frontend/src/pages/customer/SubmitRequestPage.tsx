import React, { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ShieldCheck, Tag } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { usePublicPlans } from '../../lib/hooks'
import { useToast } from '../../context/ToastContext'
import { formatINR } from '../../lib/format'
import { Button, Card, LoadingScreen, Textarea } from '../../components/ui'
import type { PricingQuote } from '../../types'

export const SubmitRequestPage: React.FC = () => {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const qc = useQueryClient()
  const { user, isAuthenticated, isCustomer } = useAuth()
  const { data: plans, isLoading: plansLoading } = usePublicPlans()

  const planId = params.get('planId') || plans?.[0]?.id || ''
  const [couponInput, setCouponInput] = useState('')
  const [appliedCode, setAppliedCode] = useState('')
  const [notes, setNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)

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
      <div className="max-w-lg mx-auto px-4 py-20 text-center">
        <Card className="p-8 space-y-4">
          <h1 className="text-2xl font-display font-bold text-white">Sign in to request membership</h1>
          <p className="text-sm text-muted">
            Register or sign in first so your application and approval status are linked to your account.
          </p>
          <div className="flex gap-3 justify-center pt-2">
            <Link to={`/login?redirect=${encodeURIComponent(`/submit-request?planId=${planId}`)}`}>
              <Button variant="secondary">Log In</Button>
            </Link>
            <Link to={`/register?redirect=${encodeURIComponent(`/submit-request?planId=${planId}`)}`}>
              <Button>Register Now</Button>
            </Link>
          </div>
        </Card>
      </div>
    )
  }

  if (plansLoading || !planId) return <LoadingScreen label="Loading plan details..." />

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSubmitting(true)
    try {
      await api.post('/membership-requests', {
        plan_id: planId,
        coupon_code: appliedCode || undefined,
        notes: notes.trim() || undefined,
      })
      toast.success('Membership request submitted! Track approval progress below.')
      qc.invalidateQueries({ queryKey: ['my-access-status'] })
      qc.invalidateQueries({ queryKey: ['my-membership-requests'] })
      navigate('/application-status')
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-12 space-y-6">
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Membership Application</p>
        <h1 className="text-3xl font-display font-bold text-white mt-1">Submit Payment Request</h1>
        <p className="text-sm text-muted mt-1">
          Our owner reviews every request and shares the official MD Fitness UPI QR code. Submitting a request does not charge you or activate membership yet.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-3 space-y-5">
          <Card className="p-6 space-y-3 text-sm">
            <h2 className="text-base font-display font-semibold text-white">Applicant Information</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Full Name</p>
                <p className="text-white font-semibold mt-0.5">{user?.full_name}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Email</p>
                <p className="text-white font-semibold mt-0.5 truncate">{user?.email}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Mobile</p>
                <p className="text-white font-semibold mt-0.5">{user?.phone}</p>
              </div>
            </div>
          </Card>

          <Card className="p-6 space-y-4">
            <h2 className="text-base font-display font-semibold text-white">Coupon Code (Optional)</h2>
            <div className="flex gap-2">
              <div className="relative flex-1">
                <Tag className="h-4 w-4 text-muted absolute left-3.5 top-3" />
                <input
                  className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-3 py-2.5 text-sm text-white uppercase placeholder:normal-case placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
                  placeholder="Enter coupon code"
                  value={couponInput}
                  onChange={(e) => setCouponInput(e.target.value)}
                />
              </div>
              <Button type="button" variant="secondary" onClick={() => setAppliedCode(couponInput.trim().toUpperCase())}>
                Apply
              </Button>
            </div>
            {quote?.coupon_error && <p className="text-xs text-red-400">{quote.coupon_error}</p>}
            {quote?.applied_coupon_code && (
              <p className="text-xs text-emerald-400">
                Applied <strong>{quote.applied_coupon_code}</strong> — saving {formatINR(quote.coupon_discount)}.
              </p>
            )}
          </Card>

          <Card className="p-6">
            <Textarea
              label="Message or Notes for Gym Admin (Optional)"
              rows={3}
              placeholder="Preferred training slot, fitness goals, or questions..."
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </Card>
        </div>

        <div className="lg:col-span-2">
          <Card className="p-6 sticky top-24 space-y-5">
            <h2 className="text-base font-display font-semibold text-white">Request Summary</h2>
            {quoteLoading || !quote ? (
              <LoadingScreen label="Calculating live price..." />
            ) : (
              <div className="space-y-3 text-sm">
                <div className="pb-3 border-b border-line">
                  <p className="text-lg font-display font-bold text-white">{quote.plan_name}</p>
                  <p className="text-xs text-muted">{quote.duration_days} Days Validity</p>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Plan Fee</span>
                  <span className="tabular-nums">{formatINR(quote.original_price)}</span>
                </div>
                {Number(quote.total_discount) > 0 && (
                  <div className="flex justify-between text-emerald-400">
                    <span>Discount</span>
                    <span className="tabular-nums">- {formatINR(quote.total_discount)}</span>
                  </div>
                )}
                {Number(quote.admission_fee) > 0 && (
                  <div className="flex justify-between">
                    <span className="text-muted">Admission Fee</span>
                    <span className="tabular-nums">+ {formatINR(quote.admission_fee)}</span>
                  </div>
                )}
                {Number(quote.tax_amount) > 0 && (
                  <div className="flex justify-between">
                    <span className="text-muted">{quote.tax_name} ({quote.tax_rate}%)</span>
                    <span className="tabular-nums">{formatINR(quote.tax_amount)}</span>
                  </div>
                )}
                <div className="pt-3 border-t border-line flex justify-between items-baseline">
                  <span className="font-semibold text-white">Total Payable</span>
                  <span className="text-2xl font-display font-bold text-accent tabular-nums">
                    {formatINR(quote.final_amount)}
                  </span>
                </div>
              </div>
            )}

            <Button type="submit" size="lg" className="w-full" loading={submitting} disabled={!quote}>
              SUBMIT MEMBERSHIP REQUEST
            </Button>

            <div className="flex items-start gap-2 text-[11px] text-muted">
              <ShieldCheck className="h-4 w-4 text-accent shrink-0 mt-0.5" />
              <span>
                After you submit, the MD Fitness owner will share their UPI QR code so you can pay directly and upload proof. Member access activates only after the owner verifies your transaction.
              </span>
            </div>
          </Card>
        </div>
      </form>
    </div>
  )
}
