import React from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Check, QrCode, ShieldCheck } from 'lucide-react'
import { usePublicPlans } from '../../lib/hooks'
import { formatINR } from '../../lib/format'
import { Button, Card, LoadingScreen } from '../../components/ui'

export const PlansPage: React.FC = () => {
  const { data: plans, isLoading } = usePublicPlans()
  const navigate = useNavigate()

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-12">
      <div className="text-center max-w-2xl mx-auto space-y-3 animate-fade-up">
        <span className="inline-flex items-center gap-2 rounded-full btn-soft-themed px-3.5 py-1 text-xs font-semibold">
          <QrCode className="h-3.5 w-3.5" /> Direct Owner-Verified UPI QR
        </span>
        <h1 className="text-3xl sm:text-5xl font-display font-extrabold text-fg leading-tight">
          Choose the plan that fits your <span className="accent-gradient-text">pace</span>.
        </h1>
        <p className="text-sm sm:text-base text-muted">
          Live pricing synced straight from MD Fitness. Apply valid coupon codes during your payment request.
        </p>
      </div>

      {isLoading ? (
        <LoadingScreen label="Loading live membership plans..." />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-6">
          {plans?.map((p) => (
            <Card
              key={p.id}
              hoverable
              className={`p-6 flex flex-col justify-between relative ${
                p.is_featured ? 'border-accent/65 ring-1 ring-accent/25' : ''
              }`}
            >
              {p.is_featured && (
                <span className="absolute -top-3 left-5 rounded-full btn-primary-themed text-[10px] font-bold uppercase tracking-wider px-3.5 py-1">
                  Recommended
                </span>
              )}
              <div>
                <div className="flex items-start justify-between gap-2">
                  <h2 className="text-xl font-display font-extrabold text-fg">{p.name}</h2>
                  {p.discount_percentage > 0 && (
                    <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 whitespace-nowrap">
                      Save {p.discount_percentage}%
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted mt-1">{p.duration_days} Days • Available Now</p>

                <div className="mt-5 flex items-baseline gap-2.5">
                  <span className="text-3xl font-display font-extrabold text-accent tabular-nums">
                    {formatINR(p.effective_price)}
                  </span>
                  {Number(p.discount_amount) > 0 && (
                    <span className="text-sm text-muted line-through tabular-nums">{formatINR(p.original_price)}</span>
                  )}
                </div>
                {Number(p.discount_amount) > 0 && (
                  <p className="text-xs font-semibold text-emerald-400 mt-1">You save {formatINR(p.discount_amount)}</p>
                )}

                <p className="text-xs text-muted mt-3 leading-relaxed">{p.description}</p>
                <ul className="mt-5 space-y-2.5 text-xs text-fg/90">
                  {p.facilities?.map((f, i) => (
                    <li key={i} className="flex items-start gap-2.5">
                      <span className="h-4 w-4 rounded-full bg-accent/15 text-accent flex items-center justify-center shrink-0 mt-0.5">
                        <Check className="h-3 w-3" />
                      </span>
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <Button
                className="w-full mt-7"
                variant={p.is_featured ? 'primary' : 'soft'}
                onClick={() => navigate(`/submit-request?planId=${p.id}`)}
              >
                Request {p.name} <ArrowRight className="h-4 w-4" />
              </Button>
            </Card>
          ))}
        </div>
      )}

      <div className="flex items-center justify-center gap-2 text-xs text-muted">
        <ShieldCheck className="h-4 w-4 text-accent shrink-0" />
        <span>Submit a payment request, scan our official UPI QR code, and upload proof for owner verification.</span>
      </div>
    </div>
  )
}
