import React from 'react'
import { QRCodeCanvas } from 'qrcode.react'
import { ShieldCheck } from 'lucide-react'
import type { Membership } from '../../types'
import { formatDate } from '../../lib/format'
import { Logo } from '../brand/Logo'
import { StatusBadge } from '../ui'

interface Props {
  membership: Membership
  gymName?: string
  compact?: boolean
}

export const MembershipCard: React.FC<Props> = ({ membership, gymName = 'Apex Iron Gym', compact }) => {
  return (
    <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-[#1B1E24] via-[#121418] to-[#0D0E11] border border-line p-5 sm:p-6 shadow-2xl">
      <div className="absolute top-0 left-0 right-0 h-1 bg-accent" />
      <div className="absolute -right-12 -top-12 h-40 w-40 rounded-full bg-accent/10 blur-3xl pointer-events-none" />

      <div className="relative flex items-start justify-between gap-4">
        <Logo name={gymName} subtitle="Digital Member Pass" size="sm" />
        <StatusBadge status={membership.status} />
      </div>

      <div className={`relative mt-6 flex ${compact ? 'flex-col sm:flex-row' : 'flex-col sm:flex-row'} items-start sm:items-end justify-between gap-5`}>
        <div className="space-y-4 flex-1 min-w-0">
          <div>
            <p className="text-[10px] uppercase tracking-[0.18em] text-muted">Member Name</p>
            <p className="text-xl font-display font-bold text-white truncate mt-0.5">
              {membership.customer_name || 'Gym Member'}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-x-6 gap-y-3">
            <div>
              <p className="text-[10px] uppercase tracking-[0.16em] text-muted">Membership No.</p>
              <p className="text-sm font-mono font-semibold text-accent mt-0.5">
                {membership.membership_number}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-[0.16em] text-muted">Plan</p>
              <p className="text-sm font-semibold text-white mt-0.5">
                {membership.plan_name_snapshot}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-[0.16em] text-muted">Start Date</p>
              <p className="text-xs font-medium text-white/90 mt-0.5">
                {formatDate(membership.start_date)}
              </p>
            </div>
            <div>
              <p className="text-[10px] uppercase tracking-[0.16em] text-muted">Expiry Date</p>
              <p className="text-xs font-medium text-white/90 mt-0.5">
                {formatDate(membership.end_date)}
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-col items-center shrink-0">
          <div className="p-2.5 bg-white rounded-xl shadow-lg">
            <QRCodeCanvas
              value={membership.verification_url}
              size={compact ? 84 : 104}
              level="M"
              includeMargin={false}
            />
          </div>
          <div className="flex items-center gap-1 text-[10px] text-muted mt-2">
            <ShieldCheck className="h-3 w-3 text-accent" />
            <span>Scan to verify</span>
          </div>
        </div>
      </div>
    </div>
  )
}
