import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { useParams, Link } from 'react-router-dom'
import { CheckCircle2, XCircle } from 'lucide-react'
import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import { Button, Card, LoadingScreen, StatusBadge } from '../../components/ui'
import { Logo } from '../../components/brand/Logo'

interface VerifyResult {
  valid: boolean
  membership_number: string
  member_display_name: string
  plan_name: string
  status: string
  start_date: string
  end_date: string
  gym_name: string
}

export const VerifyMembershipPage: React.FC = () => {
  const { code } = useParams()
  const { data, isLoading, isError } = useQuery({
    queryKey: ['verify-qr', code],
    enabled: !!code,
    queryFn: async () => (await api.get<VerifyResult>(`/memberships/verify/${code}`)).data,
  })

  return (
    <div className="min-h-screen bg-obsidian flex items-center justify-center p-4">
      <Card className="w-full max-w-md p-8 text-center space-y-5">
        <div className="flex justify-center">
          <Logo name={data?.gym_name || 'MD Fitness'} subtitle="Membership Verification" size="sm" />
        </div>
        {isLoading ? (
          <LoadingScreen label="Verifying membership pass..." />
        ) : isError || !data ? (
          <>
            <XCircle className="h-12 w-12 text-red-400 mx-auto" />
            <h1 className="text-xl font-display font-bold text-white">Invalid Membership Pass</h1>
            <p className="text-sm text-muted">This QR code is not recognized or may have been revoked.</p>
          </>
        ) : (
          <>
            {data.valid ? (
              <CheckCircle2 className="h-12 w-12 text-emerald-400 mx-auto" />
            ) : (
              <XCircle className="h-12 w-12 text-amber-300 mx-auto" />
            )}
            <div>
              <p className="text-xs uppercase tracking-[0.2em] text-accent font-bold">{data.gym_name}</p>
              <h1 className="text-2xl font-display font-bold text-white mt-1">
                {data.valid ? 'Valid Active Membership' : 'Membership Not Active'}
              </h1>
            </div>
            <div className="p-4 rounded-xl bg-obsidian border border-line text-sm text-left space-y-2">
              <div className="flex justify-between"><span className="text-muted">Member</span><span className="font-semibold">{data.member_display_name}</span></div>
              <div className="flex justify-between"><span className="text-muted">Number</span><span className="font-mono text-accent">{data.membership_number}</span></div>
              <div className="flex justify-between"><span className="text-muted">Plan</span><span>{data.plan_name}</span></div>
              <div className="flex justify-between"><span className="text-muted">Valid Till</span><span>{formatDate(data.end_date)}</span></div>
              <div className="flex justify-between items-center"><span className="text-muted">Status</span><StatusBadge status={data.status} /></div>
            </div>
          </>
        )}
        <Link to="/" className="inline-block">
          <Button variant="secondary" size="sm">Visit Gym Website</Button>
        </Link>
      </Card>
    </div>
  )
}
