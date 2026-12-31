import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  Link2,
  RefreshCw,
  Search,
  Send,
  XCircle,
} from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import {
  Button,
  Card,
  EmptyState,
  Input,
  LoadingScreen,
  Modal,
  Select,
  StatusBadge,
  Textarea,
} from '../../components/ui'
import type { MembershipRequest, PaymentMethod } from '../../types'

const STATUS_FILTERS = [
  { key: 'ALL', label: 'All' },
  { key: 'PENDING_ADMIN_REVIEW', label: 'Pending Review' },
  { key: 'APPROVED', label: 'Approved' },
  { key: 'PAYMENT_LINK_SENT', label: 'Link Sent' },
  { key: 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION', label: 'Payment Received' },
  { key: 'ACTIVATED', label: 'Activated' },
  { key: 'REJECTED', label: 'Rejected' },
]

export const AdminMembershipRequests: React.FC = () => {
  const { hasPermission } = useAuth()
  const toast = useToast()
  const qc = useQueryClient()

  const canApprove = hasPermission('approve_membership_requests')
  const canSendLinks = hasPermission('send_payment_links')
  const canConfirm = hasPermission('confirm_payments')

  const [statusFilter, setStatusFilter] = useState('ALL')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<MembershipRequest | null>(null)
  const [rejectModal, setRejectModal] = useState<MembershipRequest | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  const [linkModal, setLinkModal] = useState<MembershipRequest | null>(null)
  const [linkExpiryHours, setLinkExpiryHours] = useState('72')
  const [linkNotes, setLinkNotes] = useState('')

  const [offlineModal, setOfflineModal] = useState<MembershipRequest | null>(null)
  const [offlineMethod, setOfflineMethod] = useState<PaymentMethod>('UPI_AT_GYM')
  const [offlineRef, setOfflineRef] = useState('')
  const [offlineNotes, setOfflineNotes] = useState('')

  const { data: requests, isLoading } = useQuery({
    queryKey: ['admin-membership-requests', statusFilter, search],
    queryFn: async () =>
      (
        await api.get<MembershipRequest[]>('/admin/membership-requests', {
          params: { status: statusFilter, search: search || undefined },
        })
      ).data,
  })

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['admin-membership-requests'] })
    qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
    qc.invalidateQueries({ queryKey: ['admin-memberships'] })
    qc.invalidateQueries({ queryKey: ['admin-payments'] })
  }

  const approveMut = useMutation({
    mutationFn: async (id: string) => (await api.post<MembershipRequest>(`/admin/membership-requests/${id}/approve`)).data,
    onSuccess: (updated) => {
      toast.success(`Request ${updated.request_number} approved!`)
      setSelected(updated)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const rejectMut = useMutation({
    mutationFn: async () =>
      (await api.post<MembershipRequest>(`/admin/membership-requests/${rejectModal!.id}/reject`, { reason: rejectReason })).data,
    onSuccess: (updated) => {
      toast.info(`Request ${updated.request_number} rejected.`)
      setRejectModal(null)
      setRejectReason('')
      setSelected(updated)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const generateLinkMut = useMutation({
    mutationFn: async () =>
      (
        await api.post(`/admin/membership-requests/${linkModal!.id}/payment-link`, {
          expires_hours: Number(linkExpiryHours) || 72,
          notes: linkNotes || undefined,
          send_email: true,
        })
      ).data,
    onSuccess: async () => {
      toast.success('Razorpay Payment Link generated & sent to customer!')
      const id = linkModal!.id
      setLinkModal(null)
      setLinkNotes('')
      const { data } = await api.get<MembershipRequest>(`/admin/membership-requests/${id}`)
      setSelected(data)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const resendLinkMut = useMutation({
    mutationFn: async (linkId: string) => (await api.post(`/admin/payment-links/${linkId}/resend`)).data,
    onSuccess: () => {
      toast.success('Payment link resent to customer email.')
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const cancelLinkMut = useMutation({
    mutationFn: async (linkId: string) => (await api.post(`/admin/payment-links/${linkId}/cancel`)).data,
    onSuccess: async () => {
      toast.info('Payment link cancelled.')
      if (selected) {
        const { data } = await api.get<MembershipRequest>(`/admin/membership-requests/${selected.id}`)
        setSelected(data)
      }
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const recordOfflineMut = useMutation({
    mutationFn: async () =>
      (
        await api.post<MembershipRequest>(`/admin/membership-requests/${offlineModal!.id}/record-offline-payment`, {
          payment_method: offlineMethod,
          offline_reference: offlineRef,
          internal_notes: offlineNotes || undefined,
        })
      ).data,
    onSuccess: (updated) => {
      toast.success('Offline payment recorded. Click Confirm Payment to activate membership.')
      setOfflineModal(null)
      setOfflineRef('')
      setOfflineNotes('')
      setSelected(updated)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const confirmActivateMut = useMutation({
    mutationFn: async ({ reqId, paymentId }: { reqId: string; paymentId?: string }) =>
      (
        await api.post<MembershipRequest>(`/admin/membership-requests/${reqId}/confirm-payment`, {
          payment_id: paymentId,
        })
      ).data,
    onSuccess: (updated) => {
      toast.success(`Payment confirmed! Membership ${updated.activated_membership_number || ''} is now ACTIVE.`)
      setSelected(updated)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Membership Requests</h1>
        <p className="text-sm text-muted mt-0.5">
          Review applications, issue Razorpay payment links, verify payments, and explicitly activate memberships.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {STATUS_FILTERS.map((f) => (
          <button
            key={f.key}
            onClick={() => setStatusFilter(f.key)}
            className={`px-3.5 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
              statusFilter === f.key
                ? 'bg-accent text-obsidian border-accent'
                : 'bg-surface text-muted border-line hover:text-white'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <Card className="p-4">
        <div className="relative max-w-md">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Search request ID, email, phone, or plan..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !requests?.length ? (
          <EmptyState
            icon={<ClipboardCheck className="h-5 w-5" />}
            title="No membership requests found"
            description="Customer membership applications submitted from the website will appear here in real time."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-4 py-3">Request ID</th>
                  <th className="text-left px-4 py-3">Customer</th>
                  <th className="text-left px-4 py-3">Plan</th>
                  <th className="text-right px-4 py-3">Amount</th>
                  <th className="text-left px-4 py-3">Status</th>
                  <th className="text-left px-4 py-3">Submitted</th>
                  <th className="text-right px-4 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {requests.map((r) => (
                  <tr key={r.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3 font-mono text-xs text-accent font-semibold">{r.request_number}</td>
                    <td className="px-4 py-3">
                      <div className="text-white font-medium">{r.customer_name}</div>
                      <div className="text-xs text-muted">{r.customer_email} • {r.customer_phone}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-white/90">
                      {r.plan_name_snapshot} ({r.duration_days_snapshot}d)
                    </td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums">{formatINR(r.final_amount)}</td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        status={r.status}
                        label={
                          r.status === 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION'
                            ? 'Payment Received'
                            : humanizeEnum(r.status)
                        }
                      />
                    </td>
                    <td className="px-4 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(r.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Button variant="secondary" size="sm" onClick={() => setSelected(r)}>
                        Review
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Request Detail & Action Modal */}
      <Modal
        open={!!selected}
        onClose={() => setSelected(null)}
        title={selected ? `Request ${selected.request_number}` : ''}
        subtitle={selected ? `${selected.customer_name} • ${selected.customer_email}` : ''}
        maxWidth="max-w-2xl"
      >
        {selected && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <StatusBadge
                status={selected.status}
                label={
                  selected.status === 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION'
                    ? 'Payment Received — Awaiting Confirmation'
                    : humanizeEnum(selected.status)
                }
              />
              {selected.activated_membership_number && (
                <span className="text-xs font-mono text-emerald-400">
                  Member No: {selected.activated_membership_number}
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Plan</p>
                <p className="font-semibold text-white mt-0.5">{selected.plan_name_snapshot}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Original</p>
                <p className="font-semibold text-white mt-0.5">{formatINR(selected.plan_price_snapshot)}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Discount</p>
                <p className="font-semibold text-emerald-400 mt-0.5">-{formatINR(selected.discount_snapshot)}</p>
              </div>
              <div className="p-3 rounded-xl bg-obsidian border border-line">
                <p className="text-muted">Approved Total</p>
                <p className="font-bold text-accent text-sm mt-0.5">{formatINR(selected.final_amount)}</p>
              </div>
            </div>

            {selected.rejection_reason && (
              <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300">
                <strong>Rejection Reason:</strong> {selected.rejection_reason}
              </div>
            )}

            {/* Action Buttons strictly matching permissions & status */}
            <div className="flex flex-wrap gap-2">
              {canApprove && selected.status === 'PENDING_ADMIN_REVIEW' && (
                <>
                  <Button loading={approveMut.isPending} onClick={() => approveMut.mutate(selected.id)}>
                    <CheckCircle2 className="h-4 w-4" /> Approve Request
                  </Button>
                  <Button
                    variant="danger"
                    onClick={() => {
                      setRejectModal(selected)
                      setRejectReason('')
                    }}
                  >
                    <XCircle className="h-4 w-4" /> Reject
                  </Button>
                </>
              )}

              {canSendLinks &&
                (selected.status === 'APPROVED' || selected.status === 'PAYMENT_LINK_SENT') &&
                !selected.active_payment_link && (
                  <Button
                    onClick={() => {
                      setLinkModal(selected)
                      setLinkExpiryHours('72')
                      setLinkNotes('')
                    }}
                  >
                    <Link2 className="h-4 w-4" /> Generate Payment Link
                  </Button>
                )}

              {canConfirm &&
                (selected.status === 'APPROVED' || selected.status === 'PAYMENT_LINK_SENT') && (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setOfflineModal(selected)
                      setOfflineRef('')
                      setOfflineNotes('')
                    }}
                  >
                    Record Offline Payment
                  </Button>
                )}

              {canConfirm &&
                selected.status === 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION' && (
                  <Button
                    loading={confirmActivateMut.isPending}
                    onClick={() =>
                      confirmActivateMut.mutate({
                        reqId: selected.id,
                        paymentId: selected.payments[0]?.id,
                      })
                    }
                  >
                    <CheckCircle2 className="h-4 w-4" /> Confirm Payment & Activate Membership
                  </Button>
                )}
            </div>

            {/* Payment Links History */}
            {selected.payment_links.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-xs uppercase tracking-wider text-muted font-semibold">Payment Links</h4>
                {selected.payment_links.map((pl) => (
                  <div
                    key={pl.id}
                    className="p-3.5 rounded-xl bg-obsidian border border-line flex flex-wrap items-center justify-between gap-3 text-xs"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <StatusBadge status={pl.status} />
                        <span className="font-semibold text-white">{formatINR(pl.amount)}</span>
                        {pl.gateway_link_id && <span className="font-mono text-muted">{pl.gateway_link_id}</span>}
                      </div>
                      <a
                        href={pl.payment_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent hover:underline flex items-center gap-1 truncate max-w-xs"
                      >
                        <ExternalLink className="h-3 w-3 shrink-0" /> {pl.payment_url}
                      </a>
                    </div>
                    {canSendLinks && (pl.status === 'CREATED' || pl.status === 'SENT') && (
                      <div className="flex gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => resendLinkMut.mutate(pl.id)}>
                          <Send className="h-3 w-3" /> Resend
                        </Button>
                        <Button size="sm" variant="danger" onClick={() => cancelLinkMut.mutate(pl.id)}>
                          Cancel
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Payments History */}
            {selected.payments.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-xs uppercase tracking-wider text-muted font-semibold">Payments</h4>
                {selected.payments.map((p) => (
                  <div key={p.id} className="p-3.5 rounded-xl bg-obsidian border border-line text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-white font-semibold">{p.receipt_number}</span>
                      <StatusBadge status={p.confirmation_status} label={humanizeEnum(p.confirmation_status)} />
                    </div>
                    <div className="flex flex-wrap gap-x-4 text-muted">
                      <span>Amount: <strong className="text-white">{formatINR(p.amount)}</strong></span>
                      <span>Method: {humanizeEnum(p.payment_method)}</span>
                      <span>Ref: <strong className="font-mono text-white/90">{p.gateway_payment_id || p.offline_reference || '—'}</strong></span>
                    </div>
                    {p.verified_at && (
                      <p className="text-emerald-400">Verified at {formatDateTime(p.verified_at)}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Reject Modal */}
      <Modal open={!!rejectModal} onClose={() => setRejectModal(null)} title="Reject Membership Request">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            rejectMut.mutate()
          }}
        >
          <Textarea
            label="Reason for rejection (visible to customer)"
            rows={3}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            required
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setRejectModal(null)}>Cancel</Button>
            <Button variant="danger" type="submit" loading={rejectMut.isPending}>Reject Request</Button>
          </div>
        </form>
      </Modal>

      {/* Generate Payment Link Modal */}
      <Modal
        open={!!linkModal}
        onClose={() => setLinkModal(null)}
        title="Generate Razorpay Payment Link"
        subtitle={linkModal ? `Request ${linkModal.request_number} • ${formatINR(linkModal.final_amount)}` : ''}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            generateLinkMut.mutate()
          }}
        >
          <p className="text-xs text-muted bg-sky-500/10 border border-sky-500/25 rounded-xl p-3">
            Creates a unique Razorpay Payment Link and emails it to the customer. After payment is verified by Razorpay
            webhook, membership remains locked until an authorized admin confirms it.
          </p>
          <Input
            label="Expiry Window (Hours)"
            type="number"
            min={1}
            max={720}
            value={linkExpiryHours}
            onChange={(e) => setLinkExpiryHours(e.target.value)}
            required
          />
          <Textarea
            label="Internal Note (Optional)"
            rows={2}
            value={linkNotes}
            onChange={(e) => setLinkNotes(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setLinkModal(null)}>Cancel</Button>
            <Button type="submit" loading={generateLinkMut.isPending}>
              <RefreshCw className="h-4 w-4" /> Generate & Send Link
            </Button>
          </div>
        </form>
      </Modal>

      {/* Record Offline Payment Modal */}
      <Modal
        open={!!offlineModal}
        onClose={() => setOfflineModal(null)}
        title="Record Verified Offline Payment"
        subtitle={offlineModal ? `${offlineModal.request_number} • ${formatINR(offlineModal.final_amount)}` : ''}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            recordOfflineMut.mutate()
          }}
        >
          <Select
            label="Payment Method"
            value={offlineMethod}
            onChange={(e) => setOfflineMethod(e.target.value as PaymentMethod)}
          >
            <option value="UPI_AT_GYM">UPI at Gym</option>
            <option value="CASH_AT_GYM">Cash at Gym</option>
          </Select>
          <Input
            label="Transaction Reference / Cash Receipt #"
            placeholder="UPI UTR or receipt number"
            value={offlineRef}
            onChange={(e) => setOfflineRef(e.target.value)}
            required
          />
          <Textarea
            label="Internal Notes (Optional)"
            rows={2}
            value={offlineNotes}
            onChange={(e) => setOfflineNotes(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setOfflineModal(null)}>Cancel</Button>
            <Button type="submit" loading={recordOfflineMut.isPending}>Record Payment</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
