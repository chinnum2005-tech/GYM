import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  Bell,
  CalendarDays,
  CreditCard,
  Dumbbell,
  QrCode,
  RefreshCw,
  AlertCircle,
} from 'lucide-react'
import { api } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { usePublicSettings } from '../../lib/hooks'
import { formatDate, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen, StatusBadge } from '../../components/ui'
import { MembershipCard } from '../../components/membership/MembershipCard'
import type { Membership, NotificationItem, Payment } from '../../types'

export const CustomerDashboard: React.FC = () => {
  const { user } = useAuth()
  const { data: gym } = usePublicSettings()

  const { data: memberships, isLoading: mLoading } = useQuery({
    queryKey: ['my-memberships'],
    queryFn: async () => (await api.get<Membership[]>('/customers/me/memberships')).data,
  })
  const { data: payments } = useQuery({
    queryKey: ['my-payments'],
    queryFn: async () => (await api.get<Payment[]>('/payments/history')).data,
  })
  const { data: notifications } = useQuery({
    queryKey: ['notifications'],
    queryFn: async () => (await api.get<NotificationItem[]>('/notifications')).data,
  })

  if (mLoading) return <LoadingScreen label="Loading your member dashboard..." />

  const activeMembership = memberships?.find((m) => m.status === 'ACTIVE') || memberships?.[0]
  const latestPayment = payments?.[0]
  const pendingPayment = payments?.find((p) => p.status === 'PENDING')
  const unreadNotifs = notifications?.filter((n) => !n.is_read) || []

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-display font-bold text-white">
            Welcome, {user?.full_name.split(' ')[0]}
          </h1>
          <p className="text-sm text-muted mt-0.5">Track your membership, receipts, and renewals in one place.</p>
        </div>
        <Link to="/renew">
          <Button size="sm">
            <RefreshCw className="h-4 w-4" /> {activeMembership?.status === 'ACTIVE' ? 'Renew Membership' : 'Explore Plans'}
          </Button>
        </Link>
      </div>

      {!user?.profile_completed && (
        <Card className="p-4 border-amber-500/30 bg-amber-500/5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3 text-sm text-amber-200">
            <AlertCircle className="h-5 w-5 text-amber-300 shrink-0" />
            <span>Complete your profile (DOB, address & emergency contact) for full gym check-in readiness.</span>
          </div>
          <Link to="/profile"><Button variant="secondary" size="sm">Complete Profile</Button></Link>
        </Card>
      )}

      {pendingPayment && (
        <Card className="p-4 border-amber-500/30 bg-amber-500/5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <p className="text-sm font-semibold text-amber-200">
              Pending {humanizeEnum(pendingPayment.payment_method)} — {formatINR(pendingPayment.amount)}
            </p>
            <p className="text-xs text-muted">
              Receipt {pendingPayment.receipt_number}. {pendingPayment.instructions || 'Awaiting gym staff confirmation.'}
            </p>
          </div>
          <StatusBadge status="PENDING" label="Awaiting Confirmation" />
        </Card>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="p-5">
          <p className="text-xs text-muted">Membership Status</p>
          <div className="mt-2">
            <StatusBadge status={activeMembership?.status || 'NONE'} label={activeMembership?.status || 'No Plan'} />
          </div>
          <p className="text-xs text-muted mt-2">{activeMembership?.plan_name_snapshot || 'Explore available plans'}</p>
        </Card>
        <Card className="p-5">
          <p className="text-xs text-muted">Remaining Days</p>
          <p className="text-2xl font-display font-bold text-accent mt-1 tabular-nums">
            {activeMembership?.status === 'ACTIVE' ? activeMembership.remaining_days : 0}
          </p>
          <p className="text-xs text-muted mt-1">
            {activeMembership ? `Valid till ${formatDate(activeMembership.end_date)}` : '—'}
          </p>
        </Card>
        <Card className="p-5">
          <p className="text-xs text-muted">Start Date</p>
          <div className="flex items-center gap-2 mt-2">
            <CalendarDays className="h-4 w-4 text-accent" />
            <span className="text-sm font-semibold text-white">
              {formatDate(activeMembership?.start_date)}
            </span>
          </div>
        </Card>
        <Card className="p-5">
          <p className="text-xs text-muted">Latest Payment</p>
          <div className="flex items-center gap-2 mt-2">
            <span className="text-lg font-display font-bold text-white tabular-nums">
              {latestPayment ? formatINR(latestPayment.amount) : '—'}
            </span>
            {latestPayment && <StatusBadge status={latestPayment.status} />}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-3 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-display font-semibold text-white flex items-center gap-2">
              <QrCode className="h-5 w-5 text-accent" /> Digital Membership Card
            </h2>
            {activeMembership && (
              <Link to="/membership-card" className="text-xs text-accent hover:underline">
                Full view & Download →
              </Link>
            )}
          </div>
          {activeMembership ? (
            <MembershipCard membership={activeMembership} gymName={gym?.gym_name} compact />
          ) : (
            <Card className="p-6">
              <EmptyState
                icon={<Dumbbell className="h-6 w-6" />}
                title="No active membership yet"
                description="Pick a membership plan to unlock your digital QR pass and start training."
                action={
                  <Link to="/plans">
                    <Button>Browse Membership Plans</Button>
                  </Link>
                }
              />
            </Card>
          )}
        </div>

        <div className="lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-display font-semibold text-white flex items-center gap-2">
              <Bell className="h-5 w-5 text-accent" /> Notifications
            </h2>
            <Link to="/notifications" className="text-xs text-accent hover:underline">
              All ({unreadNotifs.length} new)
            </Link>
          </div>
          <Card className="divide-y divide-line">
            {!notifications?.length ? (
              <p className="p-6 text-sm text-muted text-center">You&apos;re all caught up.</p>
            ) : (
              notifications.slice(0, 4).map((n) => (
                <div key={n.id} className="p-4 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-white">{n.title}</p>
                    {!n.is_read && <span className="h-2 w-2 rounded-full bg-accent shrink-0" />}
                  </div>
                  <p className="text-xs text-muted leading-relaxed">{n.message}</p>
                </div>
              ))
            )}
          </Card>
        </div>
      </div>

      <Card className="overflow-hidden">
        <div className="px-5 py-4 border-b border-line flex items-center justify-between">
          <h3 className="text-sm font-display font-semibold text-white flex items-center gap-2">
            <CreditCard className="h-4 w-4 text-accent" /> Recent Transactions
          </h3>
          <Link to="/payments" className="text-xs text-accent hover:underline">View all →</Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-3">Receipt</th>
                <th className="text-left px-5 py-3">Plan</th>
                <th className="text-left px-5 py-3">Method</th>
                <th className="text-right px-5 py-3">Amount</th>
                <th className="text-left px-5 py-3">Status</th>
                <th className="text-left px-5 py-3">Date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {!payments?.length ? (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-muted text-sm">No transactions yet.</td>
                </tr>
              ) : (
                payments.slice(0, 5).map((p) => (
                  <tr key={p.id}>
                    <td className="px-5 py-3 font-mono text-xs">{p.receipt_number}</td>
                    <td className="px-5 py-3 text-muted">{p.plan_name}</td>
                    <td className="px-5 py-3 text-muted">{humanizeEnum(p.payment_method)}</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums">{formatINR(p.amount)}</td>
                    <td className="px-5 py-3"><StatusBadge status={p.status} /></td>
                    <td className="px-5 py-3 text-xs text-muted">{formatDate(p.created_at)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
