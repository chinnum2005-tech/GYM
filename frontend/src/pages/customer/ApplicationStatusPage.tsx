import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  Clock,
  Copy,
  QrCode,
  ShieldCheck,
  Upload,
  XCircle,
} from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatINR } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, Textarea } from '../../components/ui'
import type { CustomerAccessStatus, MembershipRequestStatus } from '../../types'

const STEPS: Array<{ key: MembershipRequestStatus | 'SUBMITTED'; label: string }> = [
  { key: 'REQUESTED', label: 'Payment Request Submitted' },
  { key: 'QR_SENT', label: 'Owner UPI QR Shared' },
  { key: 'PAYMENT_SUBMITTED', label: 'Proof / UTR Uploaded' },
  { key: 'UNDER_REVIEW', label: 'Owner Verification' },
  { key: 'APPROVED', label: 'Approved & Active' },
]

function stepIndexFor(status: MembershipRequestStatus): number {
  switch (status) {
    case 'REQUESTED':
      return 0
    case 'QR_SENT':
      return 1
    case 'PAYMENT_SUBMITTED':
      return 2
    case 'UNDER_REVIEW':
      return 3
    case 'APPROVED':
      return 4
    default:
      return -1
  }
}

export const ApplicationStatusPage: React.FC = () => {
  const { refreshUser } = useAuth()
  const toast = useToast()
  const qc = useQueryClient()

  const { data, isLoading } = useQuery({
    queryKey: ['access-status'],
    queryFn: async () => (await api.get<CustomerAccessStatus>('/customers/me/access-status')).data,
  })

  const req = data?.latest_request || null
  const [qrImageUrl, setQrImageUrl] = useState<string | null>(null)
  const [utrRef, setUtrRef] = useState('')
  const [proofNotes, setProofNotes] = useState('')
  const [screenshotFile, setScreenshotFile] = useState<File | null>(null)

  useEffect(() => {
    if (req?.payment_reference) setUtrRef(req.payment_reference)
  }, [req?.payment_reference])

  // Fetch authenticated Owner UPI QR code image once shared
  useEffect(() => {
    let active = true
    let objectUrl: string | null = null
    if (req?.has_qr_code && req.status !== 'REQUESTED') {
      api
        .get(`/membership-requests/${req.id}/qr-image`, { responseType: 'blob' })
        .then((resp) => {
          if (!active) return
          objectUrl = URL.createObjectURL(resp.data)
          setQrImageUrl(objectUrl)
        })
        .catch(() => {
          if (active) setQrImageUrl(null)
        })
    } else {
      setQrImageUrl(null)
    }
    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [req?.id, req?.has_qr_code, req?.status])

  const submitProofMut = useMutation({
    mutationFn: async () => {
      if (!req) throw new Error('No active request found.')
      const fd = new FormData()
      if (utrRef.trim()) fd.append('payment_reference', utrRef.trim())
      if (proofNotes.trim()) fd.append('proof_notes', proofNotes.trim())
      if (screenshotFile) fd.append('screenshot', screenshotFile)
      await api.post(`/membership-requests/${req.id}/submit-proof`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
    },
    onSuccess: () => {
      setScreenshotFile(null)
      toast.success('Payment proof submitted! Membership activates once the owner verifies your transaction.')
      qc.invalidateQueries({ queryKey: ['access-status'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const cancelMut = useMutation({
    mutationFn: async () => {
      if (!req) return
      await api.post(`/membership-requests/${req.id}/cancel`)
    },
    onSuccess: async () => {
      toast.info('Payment request cancelled.')
      qc.invalidateQueries({ queryKey: ['access-status'] })
      await refreshUser()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  if (isLoading) return <LoadingScreen label="Checking your payment request status..." />

  const currentStep = req ? stepIndexFor(req.status) : -1

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Payment &amp; Membership Status</h1>
          <p className="text-sm text-muted mt-0.5">
            Track your MD Fitness UPI QR payment request and activation status.
          </p>
        </div>
        {data?.has_active_membership && (
          <Link to="/dashboard">
            <Button>Open Member Dashboard</Button>
          </Link>
        )}
      </div>

      {data?.has_active_membership && (
        <Card className="p-5 border-emerald-500/30 bg-emerald-500/10 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0" />
            <div>
              <p className="text-sm font-semibold text-white">
                Active Membership: {data.active_plan_name} ({data.active_membership_number})
              </p>
              <p className="text-xs text-emerald-200/80">
                Valid until {data.active_expiry ? formatDate(data.active_expiry) : '—'}
              </p>
            </div>
          </div>
          <Link to="/membership-card">
            <Button variant="secondary" size="sm">View Digital Card</Button>
          </Link>
        </Card>
      )}

      {!req ? (
        <Card className="p-8 text-center space-y-4">
          <QrCode className="h-10 w-10 text-accent mx-auto" />
          <h2 className="text-lg font-display font-semibold text-white">No Payment Request Yet</h2>
          <p className="text-sm text-muted max-w-md mx-auto">
            Choose a membership plan and submit a payment request. The MD Fitness owner will send their UPI QR code so you can pay directly and upload proof.
          </p>
          <Link to="/plans">
            <Button size="lg">Browse Membership Plans</Button>
          </Link>
        </Card>
      ) : (
        <>
          <Card className="p-6 space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs font-mono text-muted">Request ID: {req.request_number}</p>
                <h2 className="text-xl font-display font-bold text-white mt-1">{req.plan_name_snapshot}</h2>
                <p className="text-sm text-muted">{req.duration_days_snapshot} days validity</p>
              </div>
              <div className="text-right">
                <p className="text-xs text-muted">Total Payable</p>
                <p className="text-2xl font-display font-bold text-accent">{formatINR(req.final_amount)}</p>
                {Number(req.admission_fee_snapshot) > 0 && (
                  <p className="text-[11px] text-muted mt-0.5 tabular-nums">
                    Plan {formatINR(req.plan_price_snapshot)} + Admission {formatINR(req.admission_fee_snapshot)}
                  </p>
                )}
              </div>
            </div>

            {/* Visual Status Progress Tracker */}
            {req.status !== 'REJECTED' && req.status !== 'CANCELLED' && (
              <div className="grid grid-cols-1 sm:grid-cols-5 gap-2 pt-2">
                {STEPS.map((s, idx) => {
                  const done = idx <= currentStep
                  return (
                    <div
                      key={s.key}
                      className={`rounded-xl border p-3 text-xs transition-all ${
                        done
                          ? 'bg-accent/10 border-accent/40 text-white'
                          : 'bg-obsidian/50 border-line text-muted'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-semibold mb-1">
                        {done ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-accent shrink-0" />
                        ) : (
                          <Clock className="h-3.5 w-3.5 opacity-50 shrink-0" />
                        )}
                        <span>Step {idx + 1}</span>
                      </div>
                      <p className="leading-snug">{s.label}</p>
                    </div>
                  )
                })}
              </div>
            )}

            {req.status === 'REQUESTED' && (
              <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 text-xs text-amber-200">
                <strong>Awaiting Owner QR Code:</strong> Your request has been received. MD Fitness will share the official UPI QR code here shortly.
              </div>
            )}

            {req.status === 'REJECTED' && (
              <div className="rounded-xl bg-red-500/10 border border-red-500/30 p-4 space-y-3">
                <div className="flex items-start gap-2 text-red-200 text-sm">
                  <XCircle className="h-5 w-5 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold">Payment Request Rejected</p>
                    <p className="text-xs mt-1">{req.rejection_reason || 'Please contact MD Fitness for details.'}</p>
                  </div>
                </div>
                <Link to="/plans">
                  <Button size="sm">Submit a New Request</Button>
                </Link>
              </div>
            )}

            {req.status === 'CANCELLED' && (
              <div className="rounded-xl bg-white/5 border border-line p-4 flex items-center justify-between gap-3">
                <p className="text-xs text-muted">This payment request was cancelled.</p>
                <Link to="/plans"><Button size="sm">Choose a Plan</Button></Link>
              </div>
            )}

            {/* QR Display & Payment Proof Upload */}
            {(req.status === 'QR_SENT' || req.status === 'PAYMENT_SUBMITTED') && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2">
                <div className="rounded-xl border border-line bg-obsidian/70 p-4 space-y-3 text-center">
                  <div className="flex items-center justify-center gap-2 text-xs font-semibold text-accent uppercase tracking-wider">
                    <QrCode className="h-4 w-4" /> Scan &amp; Pay via Any UPI App
                  </div>
                  {qrImageUrl ? (
                    <img
                      src={qrImageUrl}
                      alt="MD Fitness UPI QR Code"
                      className="max-h-60 mx-auto rounded-xl bg-white p-2 object-contain"
                    />
                  ) : (
                    <p className="text-xs text-muted py-12">Loading UPI QR code...</p>
                  )}
                  {req.upi_payee_name && (
                    <p className="text-xs text-white font-semibold">{req.upi_payee_name}</p>
                  )}
                  {req.upi_id && (
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(req.upi_id || '')
                        toast.success('UPI ID copied!')
                      }}
                      className="inline-flex items-center gap-1.5 text-xs font-mono text-accent bg-surface border border-line rounded-lg px-3 py-1.5 hover:border-accent/50"
                    >
                      {req.upi_id} <Copy className="h-3.5 w-3.5" />
                    </button>
                  )}
                  <p className="text-[11px] text-muted">
                    {req.upi_instructions || 'Pay the exact amount shown above, then upload your screenshot or UTR reference.'}
                  </p>
                </div>

                <form
                  className="space-y-4"
                  onSubmit={(e) => {
                    e.preventDefault()
                    submitProofMut.mutate()
                  }}
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-white uppercase tracking-wider">
                    <Upload className="h-4 w-4 text-accent" /> Submit Payment Proof
                  </div>
                  <Input
                    label="UPI Transaction / UTR Reference ID"
                    placeholder="e.g. 436512345678"
                    value={utrRef}
                    onChange={(e) => setUtrRef(e.target.value)}
                  />
                  <div>
                    <label className="block text-xs font-medium text-muted mb-1.5">
                      Payment Screenshot (PNG, JPEG, WEBP — max 5 MB)
                    </label>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      onChange={(e) => setScreenshotFile(e.target.files?.[0] || null)}
                      className="block w-full text-xs text-muted file:mr-3 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-accent file:text-obsidian cursor-pointer"
                    />
                    {req.has_screenshot && (
                      <p className="text-[11px] text-emerald-400 mt-1">Screenshot already uploaded. Upload again only to replace.</p>
                    )}
                  </div>
                  <Textarea
                    label="Optional Notes"
                    rows={2}
                    placeholder="Any payment note or payer name..."
                    value={proofNotes}
                    onChange={(e) => setProofNotes(e.target.value)}
                  />
                  <Button
                    type="submit"
                    className="w-full"
                    loading={submitProofMut.isPending}
                    disabled={!screenshotFile && utrRef.trim().length < 4 && !req.has_screenshot}
                  >
                    <Upload className="h-4 w-4" /> {req.status === 'PAYMENT_SUBMITTED' ? 'Update Payment Proof' : 'Submit Payment Proof'}
                  </Button>
                  <p className="text-[11px] text-muted">
                    Uploading proof does not activate membership automatically. MD Fitness will verify the transaction in their bank/UPI account first.
                  </p>
                </form>
              </div>
            )}

            {req.status === 'UNDER_REVIEW' && (
              <div className="rounded-xl bg-indigo-500/10 border border-indigo-500/30 p-4 text-xs text-indigo-200 flex items-start gap-2.5">
                <ShieldCheck className="h-5 w-5 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-white">Payment Under Owner Verification</p>
                  <p className="mt-1">Reference: <span className="font-mono">{req.payment_reference || '—'}</span>. Your membership will unlock as soon as the owner approves the transaction.</p>
                </div>
              </div>
            )}

            {(req.status === 'REQUESTED' || req.status === 'QR_SENT') && (
              <div className="flex justify-end pt-2 border-t border-line">
                <Button variant="ghost" size="sm" loading={cancelMut.isPending} onClick={() => cancelMut.mutate()}>
                  Cancel Request
                </Button>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
