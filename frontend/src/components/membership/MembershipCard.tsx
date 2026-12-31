import React from 'react'
import { QRCodeCanvas } from 'qrcode.react'
import { Dumbbell } from 'lucide-react'
import type { Membership } from '../../types'
import { formatDate } from '../../lib/format'
import { StatusBadge } from '../ui'

interface Props {
  membership: Membership
  gymName?: string
  compact?: boolean
}

export const MembershipCard: React.FC<Props> = ({ membership, gymName = 'MD Fitness', compact }) => {
  return (
    <div className="relative overflow-hidden rounded-3xl surface-card border border-line p-5 sm:p-6 keep-surface transition-transform duration-300 hover:-translate-y-1">
      {/* Accent top gradient strip */}
      <div className="absolute top-0 left-0 right-0 h-1.5" style={{ background: 'var(--btn-primary-bg)' }} />
      <div className="absolute -right-14 -top-14 h-44 w-44 rounded-full bg-accent/15 blur-3xl pointer-events-none" />

      <div className="relative flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl btn-primary-themed flex items-center justify-center shrink-0">
            <Dumbbell className="h-4.5 w-4.5" />
          </div>
          <div>
            <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-accent">{gymName}</p>
            <h3 className="text-base sm:text-lg font-display font-bold text-fg leading-tight">
              {membership.plan_name_snapshot} Pass
            </h3>
          </div>
        </div>
        <StatusBadge status={membership.status} />
      </div>

      <div className={`relative mt-6 flex ${compact ? 'flex-col gap-4' : 'flex-col sm:flex-row sm:items-end justify-between gap-5'}`}>
        <div className="space-y-3 min-w-0">
          <div>
            <p className="text-[10px] uppercase tracking-wider text-muted font-semibold">Member</p>
            <p className="text-base font-bold text-fg truncate">
              {membership.customer_name || 'Member'}
            </p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-muted font-semibold">Membership #</p>
            <p className="font-mono text-sm font-bold text-accent tracking-wide">
              {membership.membership_number}
            </p>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs">
            <div>
              <span className="text-muted block">Valid From</span>
              <span className="font-semibold text-fg">{formatDate(membership.start_date)}</span>
            </div>
            <div>
              <span className="text-muted block">Valid Until</span>
              <span className="font-semibold text-fg">{formatDate(membership.end_date)}</span>
            </div>
          </div>
        </div>

        <div className="bg-white rounded-2xl p-2.5 shrink-0 self-start sm:self-end shadow-soft border border-black/5">
          <QRCodeCanvas value={membership.verification_url} size={compact ? 84 : 96} />
        </div>
      </div>
    </div>
  )
}
