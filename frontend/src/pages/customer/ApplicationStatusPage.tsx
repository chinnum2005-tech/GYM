import React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  CheckCircle2,
  Clock,
  ExternalLink,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen, StatusBadge } from '../../components/ui'
import type { CustomerAccessStatus, MembershipRequest } from '../../types'

const STEPS = [
  'Account Created',
  'Membership Plan Selected',
  'Request Submitted',
  'Admin Review',
  'Request Approved',
  'Payment Link Sent',
  'Payment Completed',
  'Admin Confirmation',
  'Membership Activated',
]

function stepProgressFor(status?: string): number {
  switch (status) {
    case 'PENDING_ADMIN_REVIEW':
      return 3
    case 'APPROVED':
      return 5
    case 'PAYMENT_LINK_SENT':
      return 6
    case 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION':
      return 8
    case 'ACTIVATED':
      return 9
    default:
      return 1
  }
}

export const ApplicationStatusPage: React.FC = () => {
  const toast = useToast()
  const qc = useQueryClient()

  const { data: access, isLoading } = useQuery({
    queryKey: ['my-access-status'],
    queryFn: async () => (await api.get<CustomerAccessStatus>('/customers/me/access-status')).data,
  })
  const { data: allRequests } = useQuery({
    queryKey: ['my-membership-requests'],
    queryFn: async () => (await api.get<MembershipRequest[]>('/membership-requests/me')).data,
  })

  const cancelMut = useMutation({
    mutationFn: async (id: string) => api.post(`/membership-requests/${id}/cancel`),
    onSuccess: () => {
      toast.info('Membership request cancelled.')
      qc.invalidateQueries({ queryKey: ['my-access-status'] })
      qc.invalidateQueries({ queryKey: ['my-membership-requests'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  if (isLoading) return <LoadingScreen label="Loading application status..." />

  const latest = access?.latest_request
  const completedSteps = stepProgressFor(latest?.status)
  const isRejected = latest?.status === 'REJECTED'

  return (
    <div className="max-w-4xl space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-display font-bold text-white">Application Status</h1>
          <p className="text-sm text-muted mt-0.5">
            Track your membership request from review through payment verification and final activation.
          </p>
        </div>
        {access?.has_active_membership ? (
          <Link to="/dashboard">
            <Button size="sm">Open Member Dashboard →</Button>
          </Link>
        ) : access?.can_submit_request ? (
          <Link to="/plans">
            <Button size="sm">Select Membership Plan</Button>
          </Link>
        ) : null}
      </div>

      {access?.has_active_membership && (
        <Card className="p-5 border-emerald-500/30 bg-emerald-500/10 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0" />
            <div>
              <p className="text-sm font-semibold text-white">
                Active Membership: {access.active_plan_name} ({access.active_membership_number})
              </p>
              <p className="text-xs text-emerald-200">
                Full Member Dashboard and Digital QR Card access are unlocked.
              </p>
            </div>
          </div>
          <Link to="/membership-card">
            <Button size="sm" variant="secondary">View Member Card</Button>
          </Link>
        </Card>
      )}

      {!latest ? (
        <Card className="p-8">
          <EmptyState
            icon={<Clock className="h-6 w-6" />}
            title="No membership request submitted yet"
            description="Choose an active membership plan to submit your application for admin review."
            action={
              <Link to="/plans">
                <Button>Explore Membership Plans</Button>
              </Link>
            }
          />
        </Card>
      ) : (
        <Card className="p-6 space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5">
            <div>
              <p className="text-xs uppercase tracking-[0.18em] text-muted">Your Membership Request</p>
              <h2 className="text-xl font-display font-bold text-white mt-1">
                {latest.plan_name_snapshot}{' '}
                <span className="text-sm font-mono text-accent font-semibold ml-1">{latest.request_number}</span>
              </h2>
              <p className="text-xs text-muted mt-1">Submitted {formatDateTime(latest.created_at)}</p>
            </div>
            <div className="text-right space-y-1.5">
              <p className="text-2xl font-display font-bold text-accent tabular-nums">{formatINR(latest.final_amount)}</p>
              <StatusBadge
                status={latest.status}
                label={
                  latest.status === 'PENDING_ADMIN_REVIEW'
                    ? 'Awaiting Admin Review'
                    : latest.status === 'PAYMENT_LINK_SENT'
                    ? 'Payment Pending'
                    : latest.status === 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION'
                    ? 'Payment Received — Awaiting Confirmation'
                    : humanizeEnum(latest.status)
                }
              />
            </div>
          </div>

          {isRejected && (
            <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 flex items-start gap-3 text-sm text-red-200">
              <XCircle className="h-5 w-5 text-red-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Request Rejected</p>
                <p className="text-xs mt-1">{latest.rejection_reason || 'Please contact the gym reception for details.'}</p>
              </div>
            </div>
          )}

          {latest.status === 'PAYMENT_LINK_SENT' && latest.active_payment_link && (
            <div className="p-5 rounded-xl bg-sky-500/10 border border-sky-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <p className="text-sm font-semibold text-white">Your Razorpay Payment Link is Ready</p>
                <p className="text-xs text-sky-200 mt-0.5">
                  Complete payment of {formatINR(latest.active_payment_link.amount)}. Membership activates after admin confirmation.
                </p>
              </div>
              <a href={latest.active_payment_link.payment_url} target="_blank" rel="noreferrer">
                <Button>
                  Pay Now <ExternalLink className="h-4 w-4" />
                </Button>
              </a>
            </div>
          )}

          {latest.status === 'PAYMENT_RECEIVED_PENDING_ADMIN_CONFIRMATION' && (
            <div className="p-4 rounded-xl bg-purple-500/10 border border-purple-500/30 flex items-start gap-3 text-xs text-purple-200">
              <ShieldCheck className="h-5 w-5 text-purple-300 shrink-0 mt-0.5" />
              <span>
                Your verified payment has been received! An administrator will perform final confirmation shortly to
                activate your membership and unlock the Member Dashboard.
              </span>
            </div>
          )}

          {/* 9-Step Progress Tracker */}
          {!isRejected && latest.status !== 'CANCELLED' && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {STEPS.map((label, idx) => {
                const stepNum = idx + 1
                const done = stepNum <= completedSteps
                const current = stepNum === completedSteps + 1 || (completedSteps === 9 && stepNum === 9)
                return (
                  <div
                    key={label}
                    className={`p-3 rounded-xl border text-xs flex items-center gap-2.5 ${
                      done
                        ? 'bg-emerald-500/10 border-emerald-500/30 text-white'
                        : current
                        ? 'bg-accent/10 border-accent/40 text-accent'
                        : 'bg-obsidian border-line text-muted'
                    }`}
                  >
                    <span
                      className={`h-6 w-6 rounded-full flex items-center justify-center text-[11px] font-bold shrink-0 ${
                        done ? 'bg-emerald-500 text-obsidian' : current ? 'bg-accent text-obsidian' : 'bg-surface-2 text-muted'
                      }`}
                    >
                      {done ? '✓' : stepNum}
                    </span>
                    <span className="font-medium leading-tight">{label}</span>
                  </div>
                )
              })}
            </div>
          )}

          {(latest.status === 'PENDING_ADMIN_REVIEW' || latest.status === 'APPROVED') && (
            <div className="pt-2 flex justify-end">
              <Button
                variant="danger"
                size="sm"
                loading={cancelMut.isPending}
                onClick={() => cancelMut.mutate(latest.id)}
              >
                Cancel Request
              </Button>
            </div>
          )}
        </Card>
      )}

      {allRequests && allRequests.length > 1 && (
        <Card className="p-5 space-y-3">
          <h3 className="text-sm font-display font-semibold text-white">Application History</h3>
          <div className="space-y-2">
            {allRequests.map((r) => (
              <div
                key={r.id}
                className="p-3 rounded-xl bg-obsidian border border-line flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <div>
                  <span className="font-mono text-accent font-semibold">{r.request_number}</span>
                  <span className="mx-2 text-muted">•</span>
                  <span className="text-white">{r.plan_name_snapshot}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-muted">{formatDateTime(r.created_at)}</span>
                  <span className="font-semibold">{formatINR(r.final_amount)}</span>
                  <StatusBadge status={r.status} />
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
