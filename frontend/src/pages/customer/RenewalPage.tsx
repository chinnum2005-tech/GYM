import React, { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Check, Info } from 'lucide-react'
import { api } from '../../lib/api'
import { usePublicPlans, usePublicSettings } from '../../lib/hooks'
import { formatDate, formatINR } from '../../lib/format'
import { formatDurationLabel, groupPlansByCategory } from '../../lib/planCategories'
import { Button, Card, LoadingScreen } from '../../components/ui'
import type { Membership } from '../../types'

export const RenewalPage: React.FC = () => {
  const { data: plans, isLoading } = usePublicPlans()
  const { data: gym } = usePublicSettings()
  const { data: memberships } = useQuery({
    queryKey: ['my-memberships'],
    queryFn: async () => (await api.get<Membership[]>('/customers/me/memberships')).data,
  })
  const navigate = useNavigate()

  const active = memberships?.find((m) => m.status === 'ACTIVE')
  const groups = useMemo(() => groupPlansByCategory(plans || []), [plans])

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-display font-bold text-fg">Renew or Upgrade Membership</h1>
        <p className="text-sm text-muted mt-0.5">Select any active plan to extend or start your next training cycle.</p>
      </div>

      <Card className="p-4 border-accent/25 bg-accent/5 flex items-start gap-3 text-xs text-fg/90">
        <Info className="h-4 w-4 text-accent shrink-0 mt-0.5" />
        <div>
          {active ? (
            gym?.renewal_policy === 'STACK_AFTER_EXPIRY' ? (
              <span>
                You currently have an active <strong>{active.plan_name_snapshot}</strong> plan expiring on{' '}
                <strong>{formatDate(active.end_date)}</strong>. Renewing now automatically extends your validity starting right after that expiry date.
              </span>
            ) : (
              <span>
                Under the current gym renewal policy, your renewed plan starts immediately upon payment confirmation.
              </span>
            )
          ) : (
            <span>Your new membership begins immediately once payment is verified or confirmed by staff.</span>
          )}
        </div>
      </Card>

      {isLoading ? (
        <LoadingScreen />
      ) : (
        <div className="space-y-10">
          {groups.map((group) => (
            <section key={group.key} className="space-y-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2 border-b border-line/70">
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-[0.2em] text-accent">
                    {group.group === 'PT' ? 'Personal Training (PT)' : 'Regular Gym Memberships'}
                  </span>
                  <h2 className="text-xl font-display font-bold text-fg">{group.label}</h2>
                </div>
                {group.plans.some((p) => Number(p.admission_fee) > 0) && (
                  <span className="text-[11px] text-amber-400 font-semibold">
                    + {formatINR(group.plans.find((p) => Number(p.admission_fee) > 0)?.admission_fee || 500)} Admission Fee
                  </span>
                )}
              </div>
              <div
                className={`grid grid-cols-1 md:grid-cols-2 gap-5 ${
                  group.plans.length >= 4 ? 'xl:grid-cols-4' : 'xl:grid-cols-2 max-w-3xl'
                }`}
              >
                {group.plans.map((p) => {
                  const hasAdmission = Number(p.admission_fee) > 0
                  return (
                    <Card key={p.id} className={`p-5 flex flex-col justify-between ${p.is_featured ? 'border-accent/60' : ''}`}>
                      <div>
                        <h3 className="text-base font-display font-bold text-fg">{p.name}</h3>
                        <p className="text-xs text-muted mt-0.5">{formatDurationLabel(p.duration_days)}</p>
                        <div className="mt-4 flex items-baseline gap-2">
                          <span className="text-2xl font-display font-bold text-accent tabular-nums">{formatINR(p.effective_price)}</span>
                          {Number(p.discount_amount) > 0 && (
                            <span className="text-xs text-muted line-through">{formatINR(p.original_price)}</span>
                          )}
                        </div>
                        {hasAdmission ? (
                          <p className="text-[11px] text-muted mt-1 tabular-nums">
                            + {formatINR(p.admission_fee)} admission • Total{' '}
                            <span className="font-semibold text-fg">{formatINR(p.total_with_admission)}</span>
                          </p>
                        ) : (
                          <p className="text-[11px] text-emerald-400 mt-1">No admission fee</p>
                        )}
                        <ul className="mt-4 space-y-1.5 text-xs text-fg/85">
                          {p.facilities?.map((f, i) => (
                            <li key={i} className="flex items-start gap-2">
                              <Check className="h-3.5 w-3.5 text-accent shrink-0 mt-0.5" />
                              {f}
                            </li>
                          ))}
                        </ul>
                      </div>
                      <Button className="w-full mt-5" size="sm" onClick={() => navigate(`/submit-request?planId=${p.id}`)}>
                        {active ? 'Request Renewal' : 'Request Plan'}
                      </Button>
                    </Card>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  )
}
