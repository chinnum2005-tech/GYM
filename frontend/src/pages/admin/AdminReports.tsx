import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Download, FileSpreadsheet, FileText } from 'lucide-react'
import { api, downloadAuthenticatedFile } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import { formatINR } from '../../lib/format'
import { Button, Card, LoadingScreen } from '../../components/ui'

interface ReportData {
  date_from: string
  date_to: string
  gross_revenue: number
  total_refunds: number
  net_revenue: number
  transactions_count: number
  pending_payments_count: number
  new_customers_count: number
  expired_memberships_count: number
  by_day: Array<{ date: string; revenue: number }>
  by_method: Array<{ method: string; revenue: number }>
  by_plan: Array<{ plan: string; count: number; revenue: number }>
}

export const AdminReports: React.FC = () => {
  const { hasPermission } = useAuth()
  const canExportReports = hasPermission('export_reports')
  const { resolvedTheme } = useTheme()
  const chart =
    resolvedTheme === 'aurora'
      ? { accent: '#8B5CF6', grid: '#E4D6F2', axis: '#6D5E80', bg: '#FFFFFF', border: '#E4D6F2', fg: '#2B1F3A' }
      : resolvedTheme === 'light'
        ? { accent: '#4338CA', grid: '#E2E6EF', axis: '#5B6474', bg: '#FFFFFF', border: '#E2E6EF', fg: '#111827' }
        : { accent: '#C6FF3D', grid: '#2A2E37', axis: '#9CA3B2', bg: '#13151B', border: '#2C303C', fg: '#F5F7FA' }
  const [dateFrom, setDateFrom] = useState(
    new Date(Date.now() - 30 * 86400_000).toISOString().slice(0, 10)
  )
  const [dateTo, setDateTo] = useState(new Date().toISOString().slice(0, 10))

  const { data, isLoading } = useQuery({
    queryKey: ['admin-reports', dateFrom, dateTo],
    queryFn: async () =>
      (await api.get<ReportData>('/admin/reports/revenue', { params: { date_from: dateFrom, date_to: dateTo } })).data,
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Reports & Analytics</h1>
          <p className="text-sm text-muted mt-0.5">Filter by date range and export CSV or PDF financial summaries.</p>
        </div>
        {canExportReports && (
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() =>
                downloadAuthenticatedFile(
                  `/admin/reports/export.csv?date_from=${dateFrom}&date_to=${dateTo}`,
                  `revenue-report-${dateFrom}-to-${dateTo}.csv`
                )
              }
            >
              <FileSpreadsheet className="h-4 w-4 text-emerald-400" /> Export CSV
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                downloadAuthenticatedFile(
                  `/admin/reports/export.pdf?date_from=${dateFrom}&date_to=${dateTo}`,
                  `revenue-report-${dateFrom}-to-${dateTo}.pdf`
                )
              }
            >
              <FileText className="h-4 w-4 text-accent" /> Export PDF
            </Button>
          </div>
        )}
      </div>

      <Card className="p-4 flex flex-wrap items-center gap-3">
        <span className="text-xs text-muted font-medium">Date Range:</span>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="rounded-xl bg-obsidian border border-line px-3 py-2 text-xs text-white"
        />
        <span className="text-muted text-xs">to</span>
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="rounded-xl bg-obsidian border border-line px-3 py-2 text-xs text-white"
        />
      </Card>

      {isLoading || !data ? (
        <LoadingScreen />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card className="p-5">
              <p className="text-xs text-muted">Net Revenue</p>
              <p className="text-2xl font-display font-bold text-accent mt-1">{formatINR(data.net_revenue)}</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-muted">Gross Revenue</p>
              <p className="text-2xl font-display font-bold text-white mt-1">{formatINR(data.gross_revenue)}</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-muted">Refunds</p>
              <p className="text-2xl font-display font-bold text-red-400 mt-1">{formatINR(data.total_refunds)}</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-muted">Paid Transactions</p>
              <p className="text-2xl font-display font-bold text-white mt-1">{data.transactions_count}</p>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <Card className="p-5">
              <h3 className="text-sm font-display font-semibold text-white mb-4">Daily Revenue (₹)</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.by_day}>
                    <CartesianGrid strokeDasharray="3 3" stroke={chart.grid} />
                    <XAxis dataKey="date" stroke={chart.axis} fontSize={10} />
                    <YAxis stroke={chart.axis} fontSize={11} />
                    <Tooltip
                      contentStyle={{ backgroundColor: chart.bg, border: `1px solid ${chart.border}`, color: chart.fg, borderRadius: '14px' }}
                    />
                    <Bar dataKey="revenue" fill={chart.accent} radius={[8, 8, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <h3 className="text-sm font-display font-semibold text-white mb-4">Plan Performance</h3>
              {data.by_plan.length === 0 ? (
                <p className="text-sm text-muted py-12 text-center">No sales in this date range.</p>
              ) : (
                <div className="space-y-3">
                  {data.by_plan.map((pl) => (
                    <div key={pl.plan} className="p-3.5 rounded-xl bg-obsidian border border-line flex items-center justify-between">
                      <div>
                        <p className="text-sm font-semibold text-white">{pl.plan}</p>
                        <p className="text-xs text-muted">{pl.count} membership(s) sold</p>
                      </div>
                      <span className="text-base font-display font-bold text-accent">{formatINR(pl.revenue)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
