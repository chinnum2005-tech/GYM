import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, Search, Users } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, Input, LoadingScreen, Modal, Select, StatusBadge } from '../../components/ui'
import type { Membership, Payment } from '../../types'

interface CustomerRow {
  id: string
  email: string
  phone: string
  full_name: string
  date_of_birth: string | null
  gender: string | null
  address: string | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  fitness_goal: string | null
  profile_completed: boolean
  is_active: boolean
  current_membership_status: string
  current_plan_name: string | null
  current_expiry: string | null
  total_paid: string
  created_at: string
}

export const AdminCustomers: React.FC = () => {
  const { hasPermission } = useAuth()
  const canManageCustomers = hasPermission('manage_customers')
  const toast = useToast()
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editForm, setEditForm] = useState<Partial<CustomerRow> | null>(null)

  const { data, isLoading } = useQuery({
    queryKey: ['admin-customers', search, statusFilter],
    queryFn: async () =>
      (
        await api.get<{ items: CustomerRow[]; total: number }>('/admin/customers', {
          params: { search: search || undefined, membership_status: statusFilter, page_size: 100 },
        })
      ).data,
  })

  const { data: detail } = useQuery({
    queryKey: ['admin-customer-detail', selectedId],
    enabled: !!selectedId,
    queryFn: async () =>
      (
        await api.get<{
          customer: CustomerRow
          memberships: Membership[]
          payments: Payment[]
        }>(`/admin/customers/${selectedId}`)
      ).data,
  })

  const updateMut = useMutation({
    mutationFn: async ({ id, payload }: { id: string; payload: Partial<CustomerRow> }) =>
      (await api.put(`/admin/customers/${id}`, payload)).data,
    onSuccess: () => {
      toast.success('Customer record updated.')
      setEditForm(null)
      qc.invalidateQueries({ queryKey: ['admin-customers'] })
      qc.invalidateQueries({ queryKey: ['admin-customer-detail'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Customers</h1>
        <p className="text-sm text-muted mt-0.5">Search members, review history, and manage permitted customer details.</p>
      </div>

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Search by name, mobile number, or email..."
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
            <option value="NONE">No Membership</option>
          </Select>
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !data?.items.length ? (
          <EmptyState
            icon={<Users className="h-5 w-5" />}
            title="No customers found"
            description="Registered customers will appear here once they sign up on the customer portal."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Customer</th>
                  <th className="text-left px-5 py-3">Contact</th>
                  <th className="text-left px-5 py-3">Membership</th>
                  <th className="text-left px-5 py-3">Expiry</th>
                  <th className="text-right px-5 py-3">Total Paid</th>
                  <th className="text-left px-5 py-3">Account</th>
                  <th className="text-right px-5 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.items.map((c) => (
                  <tr key={c.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3 font-medium text-white">{c.full_name}</td>
                    <td className="px-5 py-3">
                      <div className="text-xs text-white/90">{c.phone}</div>
                      <div className="text-xs text-muted">{c.email}</div>
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2">
                        <StatusBadge status={c.current_membership_status} />
                        {c.current_plan_name && <span className="text-xs text-muted">{c.current_plan_name}</span>}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-xs text-muted">{formatDate(c.current_expiry)}</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums">{formatINR(c.total_paid)}</td>
                    <td className="px-5 py-3">
                      <StatusBadge status={c.is_active ? 'ACTIVE' : 'CANCELLED'} label={c.is_active ? 'Active' : 'Inactive'} />
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Button variant="ghost" size="sm" onClick={() => setSelectedId(c.id)}>
                        <Eye className="h-4 w-4" /> View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={!!selectedId && !!detail}
        onClose={() => {
          setSelectedId(null)
          setEditForm(null)
        }}
        title={detail?.customer.full_name || 'Customer Details'}
        subtitle={detail ? `${detail.customer.email} • ${detail.customer.phone}` : ''}
        maxWidth="max-w-3xl"
      >
        {detail && (
          <div className="space-y-6">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-[11px] text-muted">Status</p>
                <div className="mt-1"><StatusBadge status={detail.customer.current_membership_status} /></div>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-[11px] text-muted">Total Paid</p>
                <p className="text-sm font-bold text-accent mt-1">{formatINR(detail.customer.total_paid)}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-[11px] text-muted">Joined</p>
                <p className="text-sm text-white mt-1">{formatDate(detail.customer.created_at)}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-[11px] text-muted">Fitness Goal</p>
                <p className="text-sm text-white mt-1 truncate">{detail.customer.fitness_goal || '—'}</p>
              </div>
            </div>

            {canManageCustomers && !editForm && (
              <div className="flex gap-2">
                <Button variant="secondary" size="sm" onClick={() => setEditForm({ ...detail.customer })}>
                  Edit Profile
                </Button>
                <Button
                  variant={detail.customer.is_active ? 'danger' : 'outline'}
                  size="sm"
                  loading={updateMut.isPending}
                  onClick={() =>
                    updateMut.mutate({
                      id: detail.customer.id,
                      payload: { is_active: !detail.customer.is_active },
                    })
                  }
                >
                  {detail.customer.is_active ? 'Deactivate Account' : 'Reactivate Account'}
                </Button>
              </div>
            )}

            {editForm && (
              <div className="p-4 rounded-xl bg-obsidian border border-line space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Input
                    label="Full Name"
                    value={editForm.full_name || ''}
                    onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })}
                  />
                  <Input
                    label="Phone"
                    value={editForm.phone || ''}
                    onChange={(e) => setEditForm({ ...editForm, phone: e.target.value })}
                  />
                  <Input
                    label="Address"
                    value={editForm.address || ''}
                    onChange={(e) => setEditForm({ ...editForm, address: e.target.value })}
                  />
                  <Input
                    label="Emergency Contact"
                    value={editForm.emergency_contact_phone || ''}
                    onChange={(e) => setEditForm({ ...editForm, emergency_contact_phone: e.target.value })}
                  />
                </div>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    loading={updateMut.isPending}
                    onClick={() =>
                      updateMut.mutate({
                        id: detail.customer.id,
                        payload: {
                          full_name: editForm.full_name,
                          phone: editForm.phone,
                          address: editForm.address || undefined,
                          emergency_contact_phone: editForm.emergency_contact_phone || undefined,
                        },
                      })
                    }
                  >
                    Save Changes
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => setEditForm(null)}>Cancel</Button>
                </div>
              </div>
            )}

            <div>
              <h4 className="text-sm font-semibold text-white mb-2">Membership History</h4>
              {detail.memberships.length === 0 ? (
                <p className="text-xs text-muted">No memberships yet.</p>
              ) : (
                <div className="space-y-2">
                  {detail.memberships.map((m) => (
                    <div key={m.id} className="p-3 rounded-xl bg-obsidian border border-line flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div>
                        <span className="font-mono text-accent font-semibold">{m.membership_number}</span>
                        <span className="mx-2 text-muted">•</span>
                        <span className="text-white font-medium">{m.plan_name_snapshot}</span>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="text-muted">{formatDate(m.start_date)} → {formatDate(m.end_date)}</span>
                        <span className="font-semibold">{formatINR(m.price_paid)}</span>
                        <StatusBadge status={m.status} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h4 className="text-sm font-semibold text-white mb-2">Payment History</h4>
              {detail.payments.length === 0 ? (
                <p className="text-xs text-muted">No payments yet.</p>
              ) : (
                <div className="space-y-2">
                  {detail.payments.map((p) => (
                    <div key={p.id} className="p-3 rounded-xl bg-obsidian border border-line flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div>
                        <span className="font-mono text-white">{p.receipt_number}</span>
                        <span className="mx-2 text-muted">•</span>
                        <span className="text-muted">{humanizeEnum(p.payment_method)}</span>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="text-muted">{formatDate(p.created_at)}</span>
                        <span className="font-semibold">{formatINR(p.amount)}</span>
                        <StatusBadge status={p.status} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
