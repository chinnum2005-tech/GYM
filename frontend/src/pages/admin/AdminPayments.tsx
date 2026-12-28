import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CreditCard, Download, RotateCcw, Search } from 'lucide-react'
import { api, downloadAuthenticatedFile, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, Input, LoadingScreen, Modal, Select, StatusBadge, Textarea } from '../../components/ui'
import type { Payment } from '../../types'

export const AdminPayments: React.FC = () => {
  const { isOwner } = useAuth()
  const toast = useToast()
  const qc = useQueryClient()
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [methodFilter, setMethodFilter] = useState('ALL')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const [confirmTarget, setConfirmTarget] = useState<Payment | null>(null)
  const [offlineRef, setOfflineRef] = useState('')
  const [internalNotes, setInternalNotes] = useState('')

  const [refundTarget, setRefundTarget] = useState<Payment | null>(null)
  const [refundAmount, setRefundAmount] = useState('')
  const [refundReason, setRefundReason] = useState('')

  const { data: payments, isLoading } = useQuery({
    queryKey: ['admin-payments', search, statusFilter, methodFilter, dateFrom, dateTo],
    queryFn: async () =>
      (
        await api.get<Payment[]>('/admin/payments', {
          params: {
            search: search || undefined,
            status: statusFilter,
            method: methodFilter,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
          },
        })
      ).data,
  })

  const confirmMut = useMutation({
    mutationFn: async () =>
      (
        await api.post(`/admin/payments/${confirmTarget!.id}/confirm-offline`, {
          offline_reference: offlineRef,
          internal_notes: internalNotes || undefined,
        })
      ).data,
    onSuccess: () => {
      toast.success('Offline payment confirmed & membership activated automatically!')
      setConfirmTarget(null)
      setOfflineRef('')
      setInternalNotes('')
      qc.invalidateQueries({ queryKey: ['admin-payments'] })
      qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
      qc.invalidateQueries({ queryKey: ['admin-memberships'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const refundMut = useMutation({
    mutationFn: async () =>
      (
        await api.post(`/admin/payments/${refundTarget!.id}/refund`, {
          amount: refundAmount ? Number(refundAmount) : undefined,
          reason: refundReason,
        })
      ).data,
    onSuccess: () => {
      toast.success('Refund processed and logged.')
      setRefundTarget(null)
      setRefundAmount('')
      setRefundReason('')
      qc.invalidateQueries({ queryKey: ['admin-payments'] })
      qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Payments & Confirmations</h1>
        <p className="text-sm text-muted mt-0.5">Verify offline cash/UPI payments, review Razorpay transactions, and process refunds.</p>
      </div>

      <Card className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="relative lg:col-span-2">
          <Search className="h-4 w-4 text-muted absolute left-3.5 top-3" />
          <input
            className="w-full rounded-xl bg-obsidian border border-line pl-10 pr-4 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
            placeholder="Receipt, customer, phone, ref..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="ALL">All Statuses</option>
          <option value="PENDING">Pending</option>
          <option value="SUCCESS">Successful</option>
          <option value="FAILED">Failed</option>
          <option value="REFUNDS">Refunds</option>
        </Select>
        <Select value={methodFilter} onChange={(e) => setMethodFilter(e.target.value)}>
          <option value="ALL">All Methods</option>
          <option value="ONLINE">Online (Razorpay)</option>
          <option value="OFFLINE">Offline (Cash / UPI)</option>
          <option value="CASH_AT_GYM">Cash at Gym</option>
          <option value="UPI_AT_GYM">UPI at Gym</option>
        </Select>
        <div className="flex gap-2">
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="w-1/2 rounded-xl bg-obsidian border border-line px-2 py-2 text-xs text-white"
            title="From Date"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-1/2 rounded-xl bg-obsidian border border-line px-2 py-2 text-xs text-white"
            title="To Date"
          />
        </div>
      </Card>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !payments?.length ? (
          <EmptyState
            icon={<CreditCard className="h-5 w-5" />}
            title="No payments match filters"
            description="Adjust your search or filters to see transactions."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-4 py-3">Receipt / Reg</th>
                  <th className="text-left px-4 py-3">Customer</th>
                  <th className="text-left px-4 py-3">Plan</th>
                  <th className="text-left px-4 py-3">Method & Ref</th>
                  <th className="text-right px-4 py-3">Amount</th>
                  <th className="text-left px-4 py-3">Status</th>
                  <th className="text-left px-4 py-3">Date</th>
                  <th className="text-right px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {payments.map((p) => {
                  const isOfflinePending =
                    p.status === 'PENDING' && (p.payment_method === 'CASH_AT_GYM' || p.payment_method === 'UPI_AT_GYM')
                  const canRefund = isOwner && (p.status === 'SUCCESS' || p.status === 'PARTIALLY_REFUNDED')
                  return (
                    <tr key={p.id} className="hover:bg-white/[0.02]">
                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-white font-semibold">{p.receipt_number}</div>
                        <div className="text-[11px] text-muted">{p.registration_number}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-white font-medium">{p.customer_name || '—'}</div>
                        <div className="text-xs text-muted">{p.customer_phone}</div>
                      </td>
                      <td className="px-4 py-3 text-xs text-muted">{p.plan_name}</td>
                      <td className="px-4 py-3">
                        <div className="text-xs text-white/90">{humanizeEnum(p.payment_method)}</div>
                        <div className="text-[11px] text-muted font-mono">
                          {p.gateway_payment_id || p.offline_reference || p.gateway_order_id || '—'}
                        </div>
                        {p.confirmed_by_name && (
                          <div className="text-[10px] text-emerald-400">By {p.confirmed_by_name}</div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold tabular-nums">
                        <div>{formatINR(p.amount)}</div>
                        {Number(p.refund_amount) > 0 && (
                          <div className="text-[10px] text-red-400">-{formatINR(p.refund_amount)}</div>
                        )}
                      </td>
                      <td className="px-4 py-3"><StatusBadge status={p.status} /></td>
                      <td className="px-4 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(p.created_at)}</td>
                      <td className="px-4 py-3 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          {isOfflinePending && (
                            <Button
                              size="sm"
                              onClick={() => {
                                setConfirmTarget(p)
                                setOfflineRef('')
                                setInternalNotes('')
                              }}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" /> Confirm
                            </Button>
                          )}
                          {canRefund && (
                            <Button
                              variant="danger"
                              size="sm"
                              onClick={() => {
                                setRefundTarget(p)
                                setRefundAmount(String(Number(p.amount) - Number(p.refund_amount)))
                                setRefundReason('')
                              }}
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Download PDF Receipt"
                            onClick={() =>
                              downloadAuthenticatedFile(`/payments/${p.id}/receipt.pdf`, `receipt-${p.receipt_number}.pdf`)
                            }
                          >
                            <Download className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={!!confirmTarget}
        onClose={() => setConfirmTarget(null)}
        title="Confirm Offline Payment"
        subtitle={
          confirmTarget
            ? `${confirmTarget.customer_name} • ${confirmTarget.plan_name} • ${formatINR(confirmTarget.amount)}`
            : ''
        }
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            confirmMut.mutate()
          }}
        >
          <p className="text-xs text-muted bg-amber-500/10 border border-amber-500/25 rounded-xl p-3">
            Confirming marks this payment as <strong>SUCCESS</strong>, records your staff ID in the audit log, and
            automatically activates the customer&apos;s membership. Only confirm after verifying actual cash or UPI credit.
          </p>
          <Input
            label="Payment Reference (Cash Receipt # or UPI UTR)"
            placeholder="e.g. CASH-1042 or UPI UTR 432198..."
            value={offlineRef}
            onChange={(e) => setOfflineRef(e.target.value)}
            required
          />
          <Textarea
            label="Internal Notes (Optional)"
            rows={2}
            placeholder="Verified in merchant bank statement..."
            value={internalNotes}
            onChange={(e) => setInternalNotes(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setConfirmTarget(null)}>Cancel</Button>
            <Button type="submit" loading={confirmMut.isPending}>Confirm Payment & Activate</Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={!!refundTarget}
        onClose={() => setRefundTarget(null)}
        title="Process Refund"
        subtitle={refundTarget ? `Receipt ${refundTarget.receipt_number}` : ''}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            refundMut.mutate()
          }}
        >
          <Input
            label="Refund Amount (₹)"
            type="number"
            step="0.01"
            min="0.01"
            value={refundAmount}
            onChange={(e) => setRefundAmount(e.target.value)}
            required
          />
          <Textarea
            label="Refund Reason"
            rows={2}
            value={refundReason}
            onChange={(e) => setRefundReason(e.target.value)}
            required
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setRefundTarget(null)}>Cancel</Button>
            <Button variant="danger" type="submit" loading={refundMut.isPending}>Initiate Refund</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
