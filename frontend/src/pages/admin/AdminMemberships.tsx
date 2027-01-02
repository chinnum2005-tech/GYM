import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { History, IdCard, PauseCircle, PlayCircle, Search, XCircle } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen, Modal, Select, StatusBadge, Textarea } from '../../components/ui'
import type { Membership } from '../../types'

export const AdminMemberships: React.FC = () => {
  const { hasPermission } = useAuth()
  const canManageMemberships = hasPermission('manage_memberships')
  const toast = useToast()
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [historyTarget, setHistoryTarget] = useState<Membership | null>(null)
  const [actionModal, setActionModal] = useState<{ m: Membership; type: 'suspend' | 'reactivate' | 'cancel' } | null>(null)
  const [reason, setReason] = useState('')

  const { data: memberships, isLoading } = useQuery({
    queryKey: ['admin-memberships', search, statusFilter],
    queryFn: async () =>
      (
        await api.get<Membership[]>('/admin/memberships', {
          params: { search: search || undefined, status: statusFilter },
        })
      ).data,
  })

  const actionMut = useMutation({
    mutationFn: async () => {
      const { m, type } = actionModal!
      return (await api.post(`/admin/memberships/${m.id}/${type}`, { reason: reason || undefined })).data
    },
    onSuccess: () => {
      toast.success('Membership status updated & audited.')
      setActionModal(null)
      setReason('')
      qc.invalidateQueries({ queryKey: ['admin-memberships'] })
      qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Memberships</h1>
        <p className="text-sm text-muted mt-0.5">View active, expired, suspended, and cancelled memberships with full history.</p>
      </div>

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Search by membership #, member name, phone, or plan..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="w-full sm:w-48">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="ALL">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="EXPIRED">Expired</option>
            <option value="SUSPENDED">Suspended</option>
            <option value="CANCELLED">Cancelled</option>
          </Select>
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !memberships?.length ? (
          <EmptyState
            icon={<IdCard className="h-5 w-5" />}
            title="No memberships found"
            description="Activated memberships appear here automatically after verified payment."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-4 py-3">Member No.</th>
                  <th className="text-left px-4 py-3">Member</th>
                  <th className="text-left px-4 py-3">Plan (Snapshot)</th>
                  <th className="text-right px-4 py-3">Paid</th>
                  <th className="text-left px-4 py-3">Validity</th>
                  <th className="text-left px-4 py-3">Status</th>
                  <th className="text-right px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {memberships.map((m) => (
                  <tr key={m.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3 font-mono text-xs text-accent font-semibold">{m.membership_number}</td>
                    <td className="px-4 py-3">
                      <div className="text-white font-medium">{m.customer_name || '—'}</div>
                      <div className="text-xs text-muted">{m.customer_phone}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-white/90">{m.plan_name_snapshot}</td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums">{formatINR(m.price_paid)}</td>
                    <td className="px-4 py-3 text-xs text-muted whitespace-nowrap">
                      {formatDate(m.start_date)} → {formatDate(m.end_date)}
                      {m.status === 'ACTIVE' && (
                        <div className="text-[10px] text-emerald-400">{m.remaining_days} days left</div>
                      )}
                    </td>
                    <td className="px-4 py-3"><StatusBadge status={m.status} /></td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" onClick={() => setHistoryTarget(m)} title="View History">
                          <History className="h-3.5 w-3.5" />
                        </Button>
                        {canManageMemberships && m.status === 'ACTIVE' && (
                          <Button variant="ghost" size="sm" onClick={() => setActionModal({ m, type: 'suspend' })} title="Suspend">
                            <PauseCircle className="h-3.5 w-3.5 text-amber-300" />
                          </Button>
                        )}
                        {canManageMemberships && m.status === 'SUSPENDED' && (
                          <Button variant="ghost" size="sm" onClick={() => setActionModal({ m, type: 'reactivate' })} title="Reactivate">
                            <PlayCircle className="h-3.5 w-3.5 text-emerald-400" />
                          </Button>
                        )}
                        {canManageMemberships && (m.status === 'ACTIVE' || m.status === 'SUSPENDED') && (
                          <Button variant="ghost" size="sm" onClick={() => setActionModal({ m, type: 'cancel' })} title="Cancel">
                            <XCircle className="h-3.5 w-3.5 text-red-400" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={!!historyTarget}
        onClose={() => setHistoryTarget(null)}
        title={`Membership History — ${historyTarget?.membership_number || ''}`}
      >
        <div className="space-y-3">
          {historyTarget?.history?.map((h) => (
            <div key={h.id} className="p-3 rounded-xl bg-obsidian border border-line text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">{humanizeEnum(h.action)}</span>
                <span className="text-muted">{formatDateTime(h.created_at)}</span>
              </div>
              <div className="text-muted">
                {h.previous_status || '—'} → <span className="text-accent font-medium">{h.new_status}</span>
              </div>
              {h.note && <p className="text-white/80">{h.note}</p>}
            </div>
          ))}
        </div>
      </Modal>

      <Modal
        open={!!actionModal}
        onClose={() => setActionModal(null)}
        title={actionModal ? `${humanizeEnum(actionModal.type)} Membership` : ''}
        subtitle={actionModal?.m.membership_number}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            actionMut.mutate()
          }}
        >
          <Textarea
            label="Reason / Audit Note"
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Recorded in membership history and audit logs..."
            required
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setActionModal(null)}>Cancel</Button>
            <Button variant={actionModal?.type === 'cancel' ? 'danger' : 'primary'} type="submit" loading={actionMut.isPending}>
              Confirm {humanizeEnum(actionModal?.type || '')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
