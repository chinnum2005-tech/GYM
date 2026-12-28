import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ClipboardList, Search } from 'lucide-react'
import { api } from '../../lib/api'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { Card, EmptyState, LoadingScreen, Select, StatusBadge } from '../../components/ui'
import type { Registration } from '../../types'

export const AdminRegistrations: React.FC = () => {
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')

  const { data: regs, isLoading } = useQuery({
    queryKey: ['admin-registrations', search, statusFilter],
    queryFn: async () =>
      (
        await api.get<Registration[]>('/admin/registrations', {
          params: { search: search || undefined, status: statusFilter },
        })
      ).data,
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Registrations</h1>
        <p className="text-sm text-muted mt-0.5">Track new sign-ups, renewals, and pending checkout flows.</p>
      </div>

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Search registration number, name, phone, or email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="w-full sm:w-48">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="ALL">All Statuses</option>
            <option value="PENDING_PAYMENT">Pending Payment</option>
            <option value="DRAFT">Draft</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </Select>
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !regs?.length ? (
          <EmptyState
            icon={<ClipboardList className="h-5 w-5" />}
            title="No registrations found"
            description="Customer plan registrations will appear here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Reg #</th>
                  <th className="text-left px-5 py-3">Type</th>
                  <th className="text-left px-5 py-3">Customer</th>
                  <th className="text-left px-5 py-3">Plan Snapshot</th>
                  <th className="text-right px-5 py-3">Discount</th>
                  <th className="text-right px-5 py-3">Final Amount</th>
                  <th className="text-left px-5 py-3">Status</th>
                  <th className="text-left px-5 py-3">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {regs.map((r) => (
                  <tr key={r.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3 font-mono text-xs text-accent">{r.registration_number}</td>
                    <td className="px-5 py-3 text-xs text-muted">{humanizeEnum(r.registration_type)}</td>
                    <td className="px-5 py-3">
                      <div className="text-white font-medium">{r.full_name}</div>
                      <div className="text-xs text-muted">{r.phone} • {r.email}</div>
                    </td>
                    <td className="px-5 py-3 text-xs text-white/90">
                      {r.plan_name_snapshot} ({r.duration_days_snapshot}d)
                    </td>
                    <td className="px-5 py-3 text-right text-xs text-emerald-400">
                      {Number(r.discount_amount) > 0 ? `-${formatINR(r.discount_amount)}` : '—'}
                    </td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums">{formatINR(r.final_amount)}</td>
                    <td className="px-5 py-3"><StatusBadge status={r.status} /></td>
                    <td className="px-5 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
