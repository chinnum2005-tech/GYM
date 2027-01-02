import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Banknote,
  CheckCircle2,
  Clock,
  Eye,
  Image as ImageIcon,
  QrCode,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { usePublicSettings } from '../../lib/hooks'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatINR } from '../../lib/format'
import { Button, Card, EmptyState, Input, LoadingScreen, Modal, Select, Textarea } from '../../components/ui'
import type { MembershipRequest, MembershipRequestStatus } from '../../types'

const STATUS_BADGE: Record<MembershipRequestStatus, string> = {
  REQUESTED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  QR_SENT: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  PAYMENT_SUBMITTED: 'bg-purple-500/15 text-purple-300 border-purple-500/30',
  UNDER_REVIEW: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  APPROVED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  REJECTED: 'bg-red-500/15 text-red-300 border-red-500/30',
  CANCELLED: 'bg-white/10 text-muted border-white/15',
}

const STATUS_LABELS: Record<MembershipRequestStatus, string> = {
  REQUESTED: 'Requested',
  QR_SENT: 'QR Sent',
  PAYMENT_SUBMITTED: 'Payment Submitted',
  UNDER_REVIEW: 'Under Review',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
  CANCELLED: 'Cancelled',
}

const ScreenshotPreview: React.FC<{ requestId: string }> = ({ requestId }) => {
  const [src, setSrc] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    let url: string | null = null
    api
      .get(`/membership-requests/${requestId}/screenshot`, { responseType: 'blob' })
      .then((resp) => {
        if (!active) return
        url = URL.createObjectURL(resp.data)
        setSrc(url)
      })
      .catch(() => {
        if (active) setErr('Unable to load payment screenshot.')
      })
    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [requestId])

  if (err) return <p className="text-xs text-red-300">{err}</p>
  if (!src) return <p className="text-xs text-muted">Loading payment proof screenshot...</p>
  return (
    <a href={src} target="_blank" rel="noreferrer" className="block">
      <img
        src={src}
        alt="Member Payment Proof"
        className="max-h-80 w-full object-contain rounded-xl border border-line bg-obsidian p-2"
      />
      <span className="text-[11px] text-accent mt-1 inline-block">Click image to open full size</span>
    </a>
  )
}

export const AdminMembershipRequests: React.FC = () => {
  const { hasPermission } = useAuth()
  const { data: gym } = usePublicSettings()
  const toast = useToast()
  const qc = useQueryClient()

  const canSendQr = hasPermission('send_payment_links')
  const canApprove = hasPermission('confirm_payments')
  const canReject = hasPermission('approve_membership_requests')

  const [statusFilter, setStatusFilter] = useState('ALL')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<MembershipRequest | null>(null)

  // Modal states
  const [sendQrReq, setSendQrReq] = useState<MembershipRequest | null>(null)
  const [offlineReq, setOfflineReq] = useState<MembershipRequest | null>(null)
  const [approveReq, setApproveReq] = useState<MembershipRequest | null>(null)
  const [rejectReq, setRejectReq] = useState<MembershipRequest | null>(null)

  const [adminNotes, setAdminNotes] = useState('')
  const [offlineMethod, setOfflineMethod] = useState<'CASH_AT_GYM' | 'UPI_AT_GYM' | 'UPI_QR'>('CASH_AT_GYM')
  const [offlineRef, setOfflineRef] = useState('')
  const [paymentRef, setPaymentRef] = useState('')
  const [verifiedInBank, setVerifiedInBank] = useState(false)
  const [rejectReason, setRejectReason] = useState('')

  const { data: requests = [], isLoading } = useQuery({
    queryKey: ['admin-membership-requests', statusFilter, search],
    queryFn: async () =>
      (
        await api.get<MembershipRequest[]>('/admin/membership-requests', {
          params: { status: statusFilter, search: search.trim() || undefined },
        })
      ).data,
  })

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['admin-membership-requests'] })
    qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
    qc.invalidateQueries({ queryKey: ['admin-memberships'] })
    qc.invalidateQueries({ queryKey: ['admin-payments'] })
  }

  const sendQrMut = useMutation({
    mutationFn: async () => {
      if (!sendQrReq) return
      await api.post(`/admin/membership-requests/${sendQrReq.id}/send-qr`, {
        admin_notes: adminNotes.trim() || undefined,
        send_email: true,
      })
    },
    onSuccess: () => {
      toast.success('UPI QR code shared with the member.')
      setSendQrReq(null)
      setAdminNotes('')
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const recordOfflineMut = useMutation({
    mutationFn: async () => {
      if (!offlineReq) return
      await api.post(`/admin/membership-requests/${offlineReq.id}/record-offline-payment`, {
        payment_method: offlineMethod,
        offline_reference: offlineRef.trim(),
        internal_notes: adminNotes.trim() || undefined,
      })
    },
    onSuccess: () => {
      toast.success('Offline payment recorded. Verify & approve to activate membership.')
      setOfflineReq(null)
      setOfflineRef('')
      setAdminNotes('')
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const underReviewMut = useMutation({
    mutationFn: async (reqId: string) => {
      await api.post(`/admin/membership-requests/${reqId}/under-review`, {})
    },
    onSuccess: () => {
      toast.success('Marked as Under Review.')
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const approveMut = useMutation({
    mutationFn: async () => {
      if (!approveReq) return
      await api.post(`/admin/membership-requests/${approveReq.id}/approve`, {
        payment_reference: paymentRef.trim(),
        payment_method: 'UPI_QR',
        admin_notes: adminNotes.trim() || undefined,
        verified_in_bank: verifiedInBank,
      })
    },
    onSuccess: () => {
      toast.success('Payment approved and membership ACTIVATED!')
      setApproveReq(null)
      setSelected(null)
      setPaymentRef('')
      setAdminNotes('')
      setVerifiedInBank(false)
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const rejectMut = useMutation({
    mutationFn: async () => {
      if (!rejectReq) return
      await api.post(`/admin/membership-requests/${rejectReq.id}/reject`, {
        reason: rejectReason.trim(),
      })
    },
    onSuccess: () => {
      toast.success('Payment request rejected.')
      setRejectReq(null)
      setSelected(null)
      setRejectReason('')
      refreshAll()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const filters: Array<{ key: string; label: string }> = [
    { key: 'ALL', label: 'All' },
    { key: 'REQUESTED', label: 'Requested' },
    { key: 'QR_SENT', label: 'QR Sent' },
    { key: 'PAYMENT_SUBMITTED', label: 'Proof Submitted' },
    { key: 'UNDER_REVIEW', label: 'Under Review' },
    { key: 'APPROVED', label: 'Approved' },
    { key: 'REJECTED', label: 'Rejected' },
    { key: 'CANCELLED', label: 'Cancelled' },
  ]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">UPI QR Payment Requests</h1>
        <p className="text-sm text-muted mt-0.5">
          Share your UPI QR code, verify uploaded screenshots &amp; UTR references in your bank/UPI app, then approve to activate membership.
        </p>
      </div>

      {gym && !gym.upi_qr_configured && (
        <Card className="p-4 border-amber-500/35 bg-amber-500/10 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-xs text-amber-300">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-fg">Owner UPI QR code not uploaded yet</p>
              <p className="mt-0.5">Upload your UPI QR image before sending it to members.</p>
            </div>
          </div>
          <Link to="/admin/settings">
            <Button variant="primary" size="sm">
              <QrCode className="h-3.5 w-3.5" /> Upload QR in Gym Settings
            </Button>
          </Link>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {filters.map((f) => (
          <button
            key={f.key}
            onClick={() => setStatusFilter(f.key)}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold border transition-all duration-200 hover:-translate-y-0.5 active:scale-95 ${
              statusFilter === f.key
                ? 'btn-primary-themed border-transparent'
                : 'bg-surface text-muted border-line hover:text-fg hover:border-accent/40'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="max-w-md relative">
        <Search className="h-4 w-4 text-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
        <input
          type="text"
          placeholder="Search by request #, email, phone, plan, or UTR..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-xl bg-surface border border-line pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-muted/60 focus:border-accent focus:outline-none"
        />
      </div>

      {isLoading ? (
        <LoadingScreen />
      ) : requests.length === 0 ? (
        <EmptyState
          title="No payment requests found"
          description="Incoming member plan requests will appear here in real time."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider border-b border-line">
                <tr>
                  <th className="text-left px-4 py-3">Request</th>
                  <th className="text-left px-4 py-3">Member</th>
                  <th className="text-left px-4 py-3">Plan &amp; Amount</th>
                  <th className="text-left px-4 py-3">Proof / UTR</th>
                  <th className="text-left px-4 py-3">Status</th>
                  <th className="text-right px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {requests.map((r) => (
                  <tr key={r.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3.5">
                      <p className="font-mono text-xs text-white font-semibold">{r.request_number}</p>
                      <p className="text-[11px] text-muted">{formatDate(r.created_at)}</p>
                    </td>
                    <td className="px-4 py-3.5">
                      <p className="font-medium text-white">{r.customer_name}</p>
                      <p className="text-xs text-muted">{r.customer_phone} • {r.customer_email}</p>
                    </td>
                    <td className="px-4 py-3.5">
                      <p className="text-white font-medium">{r.plan_name_snapshot}</p>
                      <p className="text-xs text-accent font-semibold">{formatINR(r.final_amount)}</p>
                    </td>
                    <td className="px-4 py-3.5 text-xs">
                      {r.payment_reference ? (
                        <p className="font-mono text-white">{r.payment_reference}</p>
                      ) : (
                        <p className="text-muted">No UTR yet</p>
                      )}
                      {r.has_screenshot && (
                        <span className="inline-flex items-center gap-1 text-[11px] text-purple-300 mt-0.5">
                          <ImageIcon className="h-3 w-3" /> Screenshot attached
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      <span className={`inline-flex px-2.5 py-1 rounded-full text-[11px] font-semibold border ${STATUS_BADGE[r.status]}`}>
                        {STATUS_LABELS[r.status]}
                      </span>
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center justify-end gap-2">
                        <Button variant="ghost" size="sm" onClick={() => setSelected(r)}>
                          <Eye className="h-3.5 w-3.5" /> View
                        </Button>
                        {canSendQr && (r.status === 'REQUESTED' || r.status === 'QR_SENT') && (
                          <Button
                            size="sm"
                            onClick={() => {
                              setSendQrReq(r)
                              setAdminNotes(r.admin_notes || '')
                            }}
                          >
                            <QrCode className="h-3.5 w-3.5" /> {r.status === 'QR_SENT' ? 'Resend QR' : 'Send QR'}
                          </Button>
                        )}
                        {canApprove && (r.status === 'REQUESTED' || r.status === 'QR_SENT' || r.status === 'PAYMENT_SUBMITTED') && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setOfflineReq(r)
                              setOfflineMethod('CASH_AT_GYM')
                              setOfflineRef('')
                              setAdminNotes('')
                            }}
                          >
                            <Banknote className="h-3.5 w-3.5" /> Record Offline
                          </Button>
                        )}
                        {canApprove && r.status === 'PAYMENT_SUBMITTED' && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => underReviewMut.mutate(r.id)}
                          >
                            <Clock className="h-3.5 w-3.5" /> Review
                          </Button>
                        )}
                        {canApprove && (r.status === 'PAYMENT_SUBMITTED' || r.status === 'UNDER_REVIEW') && (
                          <Button
                            size="sm"
                            onClick={() => {
                              setApproveReq(r)
                              setPaymentRef(r.payment_reference || '')
                              setAdminNotes(r.admin_notes || '')
                              setVerifiedInBank(false)
                            }}
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                          </Button>
                        )}
                        {canReject && r.status !== 'APPROVED' && r.status !== 'CANCELLED' && (
                          <Button
                            variant="danger"
                            size="sm"
                            onClick={() => {
                              setRejectReq(r)
                              setRejectReason('')
                            }}
                          >
                            <XCircle className="h-3.5 w-3.5" /> Reject
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Detail & Screenshot Review Modal */}
      <Modal
        open={!!selected}
        onClose={() => setSelected(null)}
        title={selected ? `Request ${selected.request_number}` : ''}
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-2 gap-3 rounded-xl bg-obsidian/70 border border-line p-4 text-xs">
              <div><span className="text-muted">Member:</span> <p className="text-white font-semibold">{selected.customer_name}</p></div>
              <div><span className="text-muted">Phone:</span> <p className="text-white">{selected.customer_phone}</p></div>
              <div><span className="text-muted">Email:</span> <p className="text-white break-all">{selected.customer_email}</p></div>
              <div><span className="text-muted">Plan:</span> <p className="text-white font-semibold">{selected.plan_name_snapshot} ({selected.duration_days_snapshot}d)</p></div>
              <div>
                <span className="text-muted">Payable Amount:</span>
                <p className="text-accent font-bold">{formatINR(selected.final_amount)}</p>
                {Number(selected.admission_fee_snapshot) > 0 && (
                  <p className="text-[11px] text-muted tabular-nums">
                    Plan {formatINR(selected.plan_price_snapshot)} + Admission {formatINR(selected.admission_fee_snapshot)}
                  </p>
                )}
              </div>
              <div><span className="text-muted">Status:</span> <p className="text-white font-semibold">{STATUS_LABELS[selected.status]}</p></div>
              <div><span className="text-muted">UTR / Reference:</span> <p className="font-mono text-white">{selected.payment_reference || '—'}</p></div>
              <div><span className="text-muted">Membership #:</span> <p className="font-mono text-emerald-400">{selected.activated_membership_number || 'Not activated'}</p></div>
            </div>

            {selected.proof_notes && (
              <div className="text-xs rounded-xl bg-surface border border-line p-3">
                <p className="text-muted font-semibold mb-1">Member Note:</p>
                <p className="text-white">{selected.proof_notes}</p>
              </div>
            )}

            {selected.has_screenshot && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-white">Uploaded Payment Screenshot</p>
                <ScreenshotPreview requestId={selected.id} />
              </div>
            )}

            {selected.rejection_reason && (
              <div className="text-xs rounded-xl bg-red-500/10 border border-red-500/30 p-3 text-red-200">
                <strong>Rejection Reason:</strong> {selected.rejection_reason}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              {canApprove && (selected.status === 'PAYMENT_SUBMITTED' || selected.status === 'UNDER_REVIEW') && (
                <Button
                  onClick={() => {
                    setApproveReq(selected)
                    setPaymentRef(selected.payment_reference || '')
                    setAdminNotes(selected.admin_notes || '')
                    setVerifiedInBank(false)
                  }}
                >
                  <ShieldCheck className="h-4 w-4" /> Verify &amp; Approve Payment
                </Button>
              )}
              <Button variant="secondary" onClick={() => setSelected(null)}>Close</Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Send QR Modal */}
      <Modal
        open={!!sendQrReq}
        onClose={() => setSendQrReq(null)}
        title="Send Owner UPI QR Code"
      >
        {sendQrReq && (
          <div className="space-y-4">
            <p className="text-xs text-muted">
              This will share your uploaded UPI QR code with <strong className="text-white">{sendQrReq.customer_name}</strong> for{' '}
              <strong className="text-accent">{formatINR(sendQrReq.final_amount)}</strong> ({sendQrReq.plan_name_snapshot}).
            </p>
            <Textarea
              label="Optional Note / Instructions"
              rows={2}
              value={adminNotes}
              onChange={(e) => setAdminNotes(e.target.value)}
              placeholder="Please include your name in the UPI remark."
            />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setSendQrReq(null)}>Cancel</Button>
              <Button loading={sendQrMut.isPending} onClick={() => sendQrMut.mutate()}>
                <QrCode className="h-4 w-4" /> Send UPI QR Code
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Record Offline Payment Modal */}
      <Modal
        open={!!offlineReq}
        onClose={() => setOfflineReq(null)}
        title="Record Offline Payment"
      >
        {offlineReq && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              recordOfflineMut.mutate()
            }}
          >
            <p className="text-xs text-muted">
              Record a cash or direct counter UPI payment received for{' '}
              <strong className="text-white">{offlineReq.customer_name}</strong> —{' '}
              <strong className="text-accent">{formatINR(offlineReq.final_amount)}</strong> ({offlineReq.plan_name_snapshot}).
            </p>
            <Select
              label="Payment Method"
              value={offlineMethod}
              onChange={(e) => setOfflineMethod(e.target.value as 'CASH_AT_GYM' | 'UPI_AT_GYM' | 'UPI_QR')}
            >
              <option value="CASH_AT_GYM">Cash at Gym</option>
              <option value="UPI_AT_GYM">UPI at Gym</option>
              <option value="UPI_QR">UPI QR</option>
            </Select>
            <Input
              label="Receipt / Transaction Reference"
              placeholder="e.g. CASH-1042 or UPI UTR..."
              value={offlineRef}
              onChange={(e) => setOfflineRef(e.target.value)}
              required
            />
            <Textarea
              label="Internal Notes (optional)"
              rows={2}
              value={adminNotes}
              onChange={(e) => setAdminNotes(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" type="button" onClick={() => setOfflineReq(null)}>Cancel</Button>
              <Button type="submit" loading={recordOfflineMut.isPending} disabled={offlineRef.trim().length < 2}>
                <Banknote className="h-4 w-4" /> Record Payment
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Approve Payment Modal */}
      <Modal
        open={!!approveReq}
        onClose={() => setApproveReq(null)}
        title="Approve Payment & Activate Membership"
      >
        {approveReq && (
          <div className="space-y-4">
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-200">
              Never approve based on a screenshot alone. Check your actual bank/UPI statement for{' '}
              <strong>{formatINR(approveReq.final_amount)}</strong> before approving.
            </div>
            <Input
              label="Verified UPI Transaction / UTR Reference"
              placeholder="e.g. 436512345678"
              value={paymentRef}
              onChange={(e) => setPaymentRef(e.target.value)}
              required
            />
            <Textarea
              label="Internal Verification Notes (optional)"
              rows={2}
              value={adminNotes}
              onChange={(e) => setAdminNotes(e.target.value)}
            />
            <label className="flex items-start gap-2.5 text-xs text-white cursor-pointer">
              <input
                type="checkbox"
                checked={verifiedInBank}
                onChange={(e) => setVerifiedInBank(e.target.checked)}
                className="accent-accent mt-0.5"
              />
              <span>
                I confirm that I have verified receipt of <strong>{formatINR(approveReq.final_amount)}</strong> in the owner&apos;s bank/UPI transaction records.
              </span>
            </label>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setApproveReq(null)}>Cancel</Button>
              <Button
                loading={approveMut.isPending}
                disabled={!verifiedInBank || paymentRef.trim().length < 2}
                onClick={() => approveMut.mutate()}
              >
                <CheckCircle2 className="h-4 w-4" /> Approve &amp; Activate
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Reject Request Modal */}
      <Modal
        open={!!rejectReq}
        onClose={() => setRejectReq(null)}
        title="Reject Payment Request"
      >
        {rejectReq && (
          <div className="space-y-4">
            <Textarea
              label="Rejection Reason (shown to member)"
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g. Transaction reference not found in bank statement."
              required
            />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setRejectReq(null)}>Cancel</Button>
              <Button
                variant="danger"
                loading={rejectMut.isPending}
                disabled={rejectReason.trim().length < 3}
                onClick={() => rejectMut.mutate()}
              >
                <XCircle className="h-4 w-4" /> Reject Request
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
