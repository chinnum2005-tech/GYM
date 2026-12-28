import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Download, ExternalLink, QrCode } from 'lucide-react'
import { api, downloadAuthenticatedFile } from '../../lib/api'
import { usePublicSettings } from '../../lib/hooks'
import { formatDate, formatINR } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen, StatusBadge } from '../../components/ui'
import { MembershipCard } from '../../components/membership/MembershipCard'
import type { Membership } from '../../types'

export const MembershipCardPage: React.FC = () => {
  const { data: gym } = usePublicSettings()
  const { data: memberships, isLoading } = useQuery({
    queryKey: ['my-memberships'],
    queryFn: async () => (await api.get<Membership[]>('/customers/me/memberships')).data,
  })

  if (isLoading) return <LoadingScreen />

  const current = memberships?.find((m) => m.status === 'ACTIVE') || memberships?.[0]

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Digital Membership Card</h1>
        <p className="text-sm text-muted mt-0.5">
          Your QR code uses a secure opaque token — it never exposes sensitive personal data.
        </p>
      </div>

      {!current ? (
        <Card className="p-8">
          <EmptyState
            icon={<QrCode className="h-6 w-6" />}
            title="No membership card available"
            description="Your digital membership card becomes available immediately after payment confirmation."
            action={<Link to="/plans"><Button>Explore Plans</Button></Link>}
          />
        </Card>
      ) : (
        <>
          <MembershipCard membership={current} gymName={gym?.gym_name} />
          <div className="flex flex-wrap gap-3">
            <Button
              onClick={() =>
                downloadAuthenticatedFile(
                  `/memberships/${current.id}/card.pdf`,
                  `membership-card-${current.membership_number}.pdf`
                )
              }
            >
              <Download className="h-4 w-4" /> Download Card (PDF)
            </Button>
            <a href={current.verification_url} target="_blank" rel="noreferrer">
              <Button variant="secondary">
                <ExternalLink className="h-4 w-4" /> Open Verification Link
              </Button>
            </a>
          </div>

          {memberships && memberships.length > 1 && (
            <Card className="p-5 space-y-3">
              <h3 className="text-sm font-display font-semibold text-white">Membership History</h3>
              <div className="space-y-2">
                {memberships.map((m) => (
                  <div key={m.id} className="p-3 rounded-xl bg-obsidian border border-line flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div>
                      <span className="font-mono text-accent font-semibold">{m.membership_number}</span>
                      <span className="mx-2 text-muted">•</span>
                      <span>{m.plan_name_snapshot}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-muted">{formatDate(m.start_date)} – {formatDate(m.end_date)}</span>
                      <span className="font-semibold">{formatINR(m.price_paid)}</span>
                      <StatusBadge status={m.status} />
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
