import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { CreditCard, Download } from 'lucide-react'
import { api, downloadAuthenticatedFile } from '../../lib/api'
import { formatDateTime, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen, StatusBadge } from '../../components/ui'
import type { Payment } from '../../types'

export const PaymentHistoryPage: React.FC = () => {
  const { data: payments, isLoading } = useQuery({
    queryKey: ['my-payments'],
    queryFn: async () => (await api.get<Payment[]>('/payments/history')).data,
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Payment History</h1>
        <p className="text-sm text-muted mt-0.5">Download official PDF receipts for your membership transactions.</p>
      </div>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !payments?.length ? (
          <EmptyState
            icon={<CreditCard className="h-5 w-5" />}
            title="No payment records yet"
            description="Your online and offline membership payments will appear here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Transaction / Receipt</th>
                  <th className="text-left px-5 py-3">Plan</th>
                  <th className="text-left px-5 py-3">Method</th>
                  <th className="text-right px-5 py-3">Amount</th>
                  <th className="text-left px-5 py-3">Status</th>
                  <th className="text-left px-5 py-3">Date</th>
                  <th className="text-right px-5 py-3">Receipt</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {payments.map((p) => (
                  <tr key={p.id}>
                    <td className="px-5 py-3">
                      <div className="font-mono text-xs text-white font-semibold">{p.receipt_number}</div>
                      <div className="text-[11px] text-muted font-mono">
                        {p.gateway_payment_id || p.offline_reference || p.gateway_order_id || '—'}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-muted">{p.plan_name}</td>
                    <td className="px-5 py-3 text-muted">{humanizeEnum(p.payment_method)}</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums">{formatINR(p.amount)}</td>
                    <td className="px-5 py-3"><StatusBadge status={p.status} /></td>
                    <td className="px-5 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(p.paid_at || p.created_at)}</td>
                    <td className="px-5 py-3 text-right">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          downloadAuthenticatedFile(`/payments/${p.id}/receipt.pdf`, `receipt-${p.receipt_number}.pdf`)
                        }
                      >
                        <Download className="h-3.5 w-3.5" /> PDF
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
