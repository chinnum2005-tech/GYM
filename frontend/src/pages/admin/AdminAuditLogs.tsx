import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, ShieldAlert } from 'lucide-react'
import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { Card, EmptyState, LoadingScreen } from '../../components/ui'
import type { AuditLogItem } from '../../types'

export const AdminAuditLogs: React.FC = () => {
  const [action, setAction] = useState('')
  const { data: logs, isLoading } = useQuery({
    queryKey: ['admin-audit-logs', action],
    queryFn: async () => (await api.get<AuditLogItem[]>('/admin/audit-logs', { params: { action: action || undefined } })).data,
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Audit Logs</h1>
        <p className="text-sm text-muted mt-0.5">Immutable trail of price updates, payment confirmations, refunds, and status changes.</p>
      </div>

      <Card className="p-4">
        <div className="relative max-w-md">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Filter by action (e.g. UPDATE_PLAN, CONFIRM)..."
            value={action}
            onChange={(e) => setAction(e.target.value)}
          />
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !logs?.length ? (
          <EmptyState icon={<ShieldAlert className="h-5 w-5" />} title="No audit logs found" description="Administrative events are recorded here automatically." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-obsidian/60 text-muted uppercase tracking-wider">
                <tr>
                  <th className="text-left px-4 py-3">Time</th>
                  <th className="text-left px-4 py-3">Actor</th>
                  <th className="text-left px-4 py-3">Action</th>
                  <th className="text-left px-4 py-3">Entity</th>
                  <th className="text-left px-4 py-3">Changes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {logs.map((l) => (
                  <tr key={l.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3 text-muted whitespace-nowrap">{formatDateTime(l.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="text-white">{l.actor_email || 'system'}</div>
                      <div className="text-[10px] text-accent">{l.actor_role}</div>
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-white">{l.action}</td>
                    <td className="px-4 py-3 text-muted">{l.entity_type}</td>
                    <td className="px-4 py-3 font-mono text-[11px] text-muted max-w-md truncate">
                      {l.new_value ? JSON.stringify(l.new_value) : '—'}
                    </td>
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
