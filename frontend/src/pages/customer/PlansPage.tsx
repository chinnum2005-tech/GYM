import React, { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Check, Info, QrCode, ShieldCheck } from 'lucide-react'
import { usePublicPlans } from '../../lib/hooks'
import { formatINR } from '../../lib/format'
import { formatDurationLabel, groupPlansByCategory } from '../../lib/planCategories'
import { Button, Card, LoadingScreen } from '../../components/ui'

export const PlansPage: React.FC = () => {
  const { data: plans, isLoading } = usePublicPlans()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState<string>('ALL')

  const groups = useMemo(() => groupPlansByCategory(plans || []), [plans])
  const visibleGroups = activeTab === 'ALL' ? groups : groups.filter((g) => g.key === activeTab)

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20 space-y-10">
      <div className="text-center max-w-2xl mx-auto space-y-3 animate-fade-up">
        <span className="inline-flex items-center gap-2 rounded-full btn-soft-themed px-3.5 py-1 text-xs font-semibold">
          <QrCode className="h-3.5 w-3.5" /> Direct Owner-Verified UPI QR
        </span>
        <h1 className="text-3xl sm:text-5xl font-display font-extrabold text-fg leading-tight">
          MD Fitness <span className="accent-gradient-text">Membership Plans</span>
        </h1>
        <p className="text-sm sm:text-base text-muted">
          Live pricing synced straight from MD Fitness. Regular gym plans include a clearly itemized one-time ₹500 admission fee.
        </p>
      </div>

      {/* Category Filter Tabs */}
      {!isLoading && groups.length > 0 && (
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('ALL')}
            className={`px-4 py-2 rounded-full text-xs font-semibold transition-all border ${
              activeTab === 'ALL'
                ? 'btn-primary-themed border-transparent shadow-soft'
                : 'bg-surface border-line text-muted hover:text-fg hover:border-accent/40'
            }`}
          >
            All Plans ({plans?.length || 0})
          </button>
          {groups.map((g) => (
            <button
              key={g.key}
              type="button"
              onClick={() => setActiveTab(g.key)}
              className={`px-4 py-2 rounded-full text-xs font-semibold transition-all border ${
                activeTab === g.key
                  ? 'btn-primary-themed border-transparent shadow-soft'
                  : 'bg-surface border-line text-muted hover:text-fg hover:border-accent/40'
              }`}
            >
              {g.label} ({g.plans.length})
            </button>
          ))}
        </div>
      )}

      {isLoading ? (
        <LoadingScreen label="Loading live membership plans..." />
      ) : (
        <div className="space-y-12">
          {visibleGroups.map((group) => (
            <section key={group.key} className="space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2 pb-3 border-b border-line/70">
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-[0.2em] text-accent">
                    {group.group === 'PT' ? 'Personal Training (PT)' : 'Regular Gym Memberships'}
                  </span>
                  <h2 className="text-2xl sm:text-3xl font-display font-extrabold text-fg mt-0.5">
                    {group.label}
                  </h2>
                  {group.subtitle && <p className="text-xs text-muted mt-1">{group.subtitle}</p>}
                </div>
                {group.plans.some((p) => Number(p.admission_fee) > 0) && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/25 px-3 py-1 text-xs font-semibold self-start sm:self-auto">
                    + {formatINR(group.plans.find((p) => Number(p.admission_fee) > 0)?.admission_fee || 500)} Admission Fee
                  </span>
                )}
              </div>

              <div
                className={`grid grid-cols-1 md:grid-cols-2 gap-6 ${
                  group.plans.length >= 4 ? 'xl:grid-cols-4' : 'xl:grid-cols-2 max-w-4xl'
                }`}
              >
                {group.plans.map((p) => {
                  const hasAdmission = Number(p.admission_fee) > 0
                  const totalPayable = Number(p.total_with_admission || p.effective_price)
                  return (
                    <Card
                      key={p.id}
                      hoverable
                      className={`p-6 flex flex-col justify-between relative ${
                        p.is_featured ? 'border-accent/65 ring-1 ring-accent/25' : ''
                      }`}
                    >
                      {p.is_featured && (
                        <span className="absolute -top-3 left-5 rounded-full btn-primary-themed text-[10px] font-bold uppercase tracking-wider px-3.5 py-1">
                          Popular
                        </span>
                      )}
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-lg font-display font-extrabold text-fg leading-snug">{p.name}</h3>
                          {p.discount_percentage > 0 && (
                            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 whitespace-nowrap">
                              Save {p.discount_percentage}%
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-muted mt-1">{formatDurationLabel(p.duration_days)}</p>

                        <div className="mt-5 flex items-baseline gap-2.5">
                          <span className="text-3xl font-display font-extrabold text-accent tabular-nums">
                            {formatINR(p.effective_price)}
                          </span>
                          {Number(p.discount_amount) > 0 && (
                            <span className="text-sm text-muted line-through tabular-nums">
                              {formatINR(p.original_price)}
                            </span>
                          )}
                        </div>

                        {hasAdmission ? (
                          <div className="mt-2 rounded-xl bg-obsidian/60 border border-line/80 px-3 py-2 text-[11px] space-y-1">
                            <div className="flex justify-between text-muted">
                              <span>Admission fee</span>
                              <span className="tabular-nums">+ {formatINR(p.admission_fee)}</span>
                            </div>
                            <div className="flex justify-between font-bold text-fg pt-1 border-t border-line/60">
                              <span>Total payable</span>
                              <span className="tabular-nums text-accent">{formatINR(totalPayable)}</span>
                            </div>
                          </div>
                        ) : (
                          <p className="mt-2 text-[11px] font-semibold text-emerald-400">
                            No admission fee • Total {formatINR(totalPayable)}
                          </p>
                        )}

                        <p className="text-xs text-muted mt-3 leading-relaxed">{p.description}</p>
                        <ul className="mt-4 space-y-2 text-xs text-fg/90">
                          {p.facilities?.map((f, i) => (
                            <li key={i} className="flex items-start gap-2">
                              <span className="h-4 w-4 rounded-full bg-accent/15 text-accent flex items-center justify-center shrink-0 mt-0.5">
                                <Check className="h-3 w-3" />
                              </span>
                              <span>{f}</span>
                            </li>
                          ))}
                        </ul>
                      </div>

                      <Button
                        className="w-full mt-6"
                        variant={p.is_featured ? 'primary' : 'soft'}
                        onClick={() => navigate(`/submit-request?planId=${p.id}`)}
                      >
                        Request Plan <ArrowRight className="h-4 w-4" />
                      </Button>
                    </Card>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      )}

      {/* Cardio Pending Confirmation Note */}
      <Card className="p-4 border-line/80 bg-surface/60 flex items-start gap-3 text-xs text-muted max-w-3xl mx-auto">
        <Info className="h-4 w-4 text-accent shrink-0 mt-0.5" />
        <span>
          <strong className="text-fg">Looking for Cardio access?</strong> Cardio pricing and inclusion details are currently being finalized — please enquire at the MD Fitness front desk before submitting your request.
        </span>
      </Card>

      <div className="flex items-center justify-center gap-2 text-xs text-muted">
        <ShieldCheck className="h-4 w-4 text-accent shrink-0" />
        <span>Submit a payment request, scan our official UPI QR code, and upload proof for owner verification.</span>
      </div>
    </div>
  )
}
