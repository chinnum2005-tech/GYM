import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Check, Info } from 'lucide-react'
import { api } from '../../lib/api'
import { usePublicPlans, usePublicSettings } from '../../lib/hooks'
import { formatDate, formatINR } from '../../lib/format'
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

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Renew or Upgrade Membership</h1>
        <p className="text-sm text-muted mt-0.5">Select any active plan to extend or start your next training cycle.</p>
      </div>

      <Card className="p-4 border-accent/25 bg-accent/5 flex items-start gap-3 text-xs text-white/90">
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
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
          {plans?.map((p) => (
            <Card key={p.id} className={`p-5 flex flex-col justify-between ${p.is_featured ? 'border-accent/60' : ''}`}>
              <div>
                <h3 className="text-lg font-display font-bold text-white">{p.name}</h3>
                <p className="text-xs text-muted">{p.duration_days} Days</p>
                <div className="mt-4 flex items-baseline gap-2">
                  <span className="text-2xl font-display font-bold text-accent tabular-nums">{formatINR(p.effective_price)}</span>
                  {Number(p.discount_amount) > 0 && (
                    <span className="text-xs text-muted line-through">{formatINR(p.original_price)}</span>
                  )}
                </div>
                <ul className="mt-4 space-y-1.5 text-xs text-white/85">
                  {p.facilities?.map((f, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <Check className="h-3.5 w-3.5 text-accent shrink-0 mt-0.5" />
                      {f}
                    </li>
                  ))}
                </ul>
              </div>
              <Button className="w-full mt-5" size="sm" onClick={() => navigate(`/submit-request?planId=${p.id}`)}>
                {active ? 'Request Renewal: ' : 'Request '}{p.name}
              </Button>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
