import React from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  AlertCircle,
  BadgeIndianRupee,
  Clock,
  CreditCard,
  TrendingUp,
  UserPlus,
  Users,
  XCircle,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { useTheme } from '../../context/ThemeContext'
import { Button, Card, LoadingScreen, StatusBadge } from '../../components/ui'
import type { Payment } from '../../types'

interface DashboardData {
  summary: {
    total_customers: number
    active_memberships: number
    expired_memberships: number
    pending_registrations: number
    pending_payments: number
    new_membership_requests?: number
    requests_awaiting_approval?: number
    approved_awaiting_payment?: number
    payments_awaiting_confirmation?: number
    pending_staff_invitations?: number
    total_revenue: number
    monthly_revenue: number
    new_customers_this_month: number
  }
  charts: {
    monthly_revenue: Array<{ month: string; revenue: number }>
    membership_sales: Array<{ month: string; sales: number }>
    membership_status: Array<{ name: string; value: number }>
    popular_plans: Array<{ plan: string; members: number }>
    payment_methods: Array<{ method: string; amount: number; count: number }>
    registration_trends: Array<{ month: string; registrations: number }>
  }
  recent_payments: Payment[]
}

const THEME_CHART_PALETTE = {
  dark: {
    accent: '#C6FF3D',
    grid: '#2A2E37',
    axis: '#9CA3B2',
    tooltipBg: '#13151B',
    tooltipBorder: '#2C303C',
    tooltipText: '#F5F7FA',
    pie: ['#C6FF3D', '#EF4444', '#F59E0B', '#6B7280'],
  },
  light: {
    accent: '#4338CA',
    grid: '#E2E6EF',
    axis: '#5B6474',
    tooltipBg: '#FFFFFF',
    tooltipBorder: '#E2E6EF',
    tooltipText: '#111827',
    pie: ['#4338CA', '#EF4444', '#F59E0B', '#94A3B8'],
  },
  aurora: {
    accent: '#8B5CF6',
    grid: '#E4D6F2',
    axis: '#6D5E80',
    tooltipBg: '#FFFFFF',
    tooltipBorder: '#E4D6F2',
    tooltipText: '#2B1F3A',
    pie: ['#8B5CF6', '#EC4899', '#FB923C', '#94A3B8'],
  },
}

export const AdminDashboard: React.FC = () => {
  const { resolvedTheme } = useTheme()
  const pal = THEME_CHART_PALETTE[resolvedTheme]
  const PIE_COLORS = pal.pie
  const TOOLTIP_STYLE = {
    backgroundColor: pal.tooltipBg,
    border: `1px solid ${pal.tooltipBorder}`,
    borderRadius: '14px',
    color: pal.tooltipText,
    fontSize: '12px',
    boxShadow: '0 8px 24px rgba(0,0,0,0.12)',
  }

  const { data, isLoading } = useQuery({
    queryKey: ['admin-dashboard'],
    queryFn: async () => (await api.get<DashboardData>('/admin/dashboard')).data,
  })

  if (isLoading || !data) return <LoadingScreen label="Loading live dashboard metrics..." />

  const s = data.summary
  const kpis = [
    { label: 'New Requests', value: (s.new_membership_requests ?? 0).toLocaleString('en-IN'), icon: Clock, accent: 'text-amber-300' },
    { label: 'Awaiting Payment', value: (s.approved_awaiting_payment ?? 0).toLocaleString('en-IN'), icon: AlertCircle, accent: 'text-sky-300' },
    { label: 'Confirm Payments', value: (s.payments_awaiting_confirmation ?? 0).toLocaleString('en-IN'), icon: CreditCard, accent: 'text-purple-300' },
    { label: 'Pending Staff Invites', value: (s.pending_staff_invitations ?? 0).toLocaleString('en-IN'), icon: UserPlus, accent: 'text-white' },
    { label: 'Total Customers', value: s.total_customers.toLocaleString('en-IN'), icon: Users, accent: 'text-white' },
    { label: 'Active Memberships', value: s.active_memberships.toLocaleString('en-IN'), icon: TrendingUp, accent: 'text-accent' },
    { label: 'Expired Memberships', value: s.expired_memberships.toLocaleString('en-IN'), icon: XCircle, accent: 'text-red-400' },
    { label: 'Total Revenue', value: formatINR(s.total_revenue), icon: BadgeIndianRupee, accent: 'text-accent' },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Dashboard Overview</h1>
          <p className="text-sm text-muted mt-0.5">Live metrics calculated directly from the database.</p>
        </div>
        {((s.new_membership_requests ?? 0) > 0 || (s.payments_awaiting_confirmation ?? 0) > 0) && (
          <Link to="/admin/membership-requests">
            <Button variant="soft" size="sm">
              {s.new_membership_requests ?? 0} request(s) to review • {s.payments_awaiting_confirmation ?? 0} payment(s) to confirm →
            </Button>
          </Link>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((k) => (
          <Card key={k.label} hoverable className="p-5 flex items-start justify-between gap-3">
            <div>
              <p className="text-xs font-semibold text-muted">{k.label}</p>
              <p className={`text-2xl font-display font-extrabold tabular-nums mt-1.5 ${k.accent}`}>{k.value}</p>
            </div>
            <div className="h-10 w-10 rounded-xl btn-soft-themed flex items-center justify-center shrink-0">
              <k.icon className="h-4.5 w-4.5" />
            </div>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">Monthly Revenue (₹)</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.charts.monthly_revenue}>
                <defs>
                  <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={pal.accent} stopOpacity={0.35} />
                    <stop offset="95%" stopColor={pal.accent} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={pal.grid} />
                <XAxis dataKey="month" stroke={pal.axis} fontSize={11} />
                <YAxis stroke={pal.axis} fontSize={11} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Area type="monotone" dataKey="revenue" stroke={pal.accent} strokeWidth={2.5} fill="url(#revGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">Membership Sales</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.charts.membership_sales}>
                <CartesianGrid strokeDasharray="3 3" stroke={pal.grid} />
                <XAxis dataKey="month" stroke={pal.axis} fontSize={11} />
                <YAxis stroke={pal.axis} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="sales" fill={pal.accent} radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">Active vs Expired Memberships</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.charts.membership_status}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={56}
                  outerRadius={86}
                  paddingAngle={3}
                >
                  {data.charts.membership_status.map((_, idx) => (
                    <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Legend wrapperStyle={{ fontSize: '12px', color: pal.axis }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">Popular Membership Plans</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.charts.popular_plans} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke={pal.grid} />
                <XAxis type="number" stroke={pal.axis} fontSize={11} allowDecimals={false} />
                <YAxis dataKey="plan" type="category" stroke={pal.axis} fontSize={11} width={100} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="members" fill={pal.pie[0]} radius={[0, 8, 8, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">Payment Method Distribution</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.charts.payment_methods}>
                <CartesianGrid strokeDasharray="3 3" stroke={pal.grid} />
                <XAxis dataKey="method" stroke={pal.axis} fontSize={11} />
                <YAxis stroke={pal.axis} fontSize={11} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="amount" fill={pal.pie[1] === '#EC4899' ? '#EC4899' : '#38BDF8'} radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-display font-semibold text-white mb-4">New Registration Trends</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.charts.registration_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke={pal.grid} />
                <XAxis dataKey="month" stroke={pal.axis} fontSize={11} />
                <YAxis stroke={pal.axis} fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Line type="monotone" dataKey="registrations" stroke={pal.accent} strokeWidth={2.5} dot={{ fill: pal.accent, r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="px-5 py-4 border-b border-line flex items-center justify-between">
          <h3 className="text-sm font-display font-semibold text-white">Recent Payments</h3>
          <Link to="/admin/payments" className="text-xs text-accent hover:underline">View all →</Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-3">Receipt</th>
                <th className="text-left px-5 py-3">Customer</th>
                <th className="text-left px-5 py-3">Plan</th>
                <th className="text-left px-5 py-3">Method</th>
                <th className="text-right px-5 py-3">Amount</th>
                <th className="text-left px-5 py-3">Status</th>
                <th className="text-left px-5 py-3">Date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.recent_payments.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-8 text-center text-muted text-sm">No payments recorded yet.</td>
                </tr>
              ) : (
                data.recent_payments.map((p) => (
                  <tr key={p.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3 font-mono text-xs text-white">{p.receipt_number}</td>
                    <td className="px-5 py-3">{p.customer_name || '—'}</td>
                    <td className="px-5 py-3 text-muted">{p.plan_name || '—'}</td>
                    <td className="px-5 py-3 text-muted">{humanizeEnum(p.payment_method)}</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums">{formatINR(p.amount)}</td>
                    <td className="px-5 py-3"><StatusBadge status={p.status} /></td>
                    <td className="px-5 py-3 text-xs text-muted">{formatDateTime(p.created_at)}</td>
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
