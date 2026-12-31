import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ShieldCheck, XCircle } from 'lucide-react'
import { api, extractErrorMessage, setStoredTokens } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { Logo } from '../../components/brand/Logo'
import { Button, Card, Input, LoadingScreen } from '../../components/ui'
import type { AuthResponse } from '../../types'

interface VerifyInvite {
  valid: boolean
  email: string
  full_name: string
  designation: string
  permission_keys: string[]
  expires_at: string
}

export const AcceptInvitePage: React.FC = () => {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const navigate = useNavigate()
  const toast = useToast()
  const { refreshUser } = useAuth()

  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const { data: invite, isLoading, isError, error } = useQuery({
    queryKey: ['verify-invite', token],
    enabled: !!token,
    retry: false,
    queryFn: async () => (await api.get<VerifyInvite>('/auth/invitations/verify', { params: { token } })).data,
  })

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault()
    if (password !== confirmPassword) {
      return toast.error('Passwords do not match.')
    }
    setSubmitting(true)
    try {
      const { data } = await api.post<AuthResponse>('/auth/invitations/accept', {
        token,
        password,
        phone: phone.trim() || undefined,
      })
      if (data.access_token) {
        setStoredTokens(data.access_token)
      }
      await refreshUser()
      toast.success('Staff account activated! Welcome to the Admin Console.')
      navigate('/admin')
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-obsidian flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <Logo name="MD Fitness" subtitle="Staff Invitation" />
        </div>

        <Card className="p-6 sm:p-8">
          {!token || isError ? (
            <div className="text-center space-y-4">
              <XCircle className="h-10 w-10 text-red-400 mx-auto" />
              <h1 className="text-lg font-display font-bold text-white">Invitation Unavailable</h1>
              <p className="text-xs text-muted">
                {!token ? 'No invitation token provided.' : extractErrorMessage(error, 'This link is invalid, expired, or already used.')}
              </p>
              <Link to="/admin/login"><Button variant="secondary" size="sm">Go to Admin Login</Button></Link>
            </div>
          ) : isLoading || !invite ? (
            <LoadingScreen label="Verifying invitation token..." />
          ) : (
            <form onSubmit={handleAccept} className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <ShieldCheck className="h-4 w-4" /> Activate Your Staff Account
              </div>
              <div className="p-3.5 rounded-xl bg-obsidian border border-line text-xs space-y-1">
                <p className="text-white font-semibold">{invite.full_name} — {invite.designation}</p>
                <p className="text-muted">{invite.email}</p>
                <p className="text-emerald-400">{invite.permission_keys.length} assigned permission(s)</p>
              </div>
              <Input
                label="Mobile Number (10-15 digits)"
                placeholder="9876543210"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
              <Input
                label="Create Password (min 8 characters)"
                type="password"
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <Input
                label="Confirm Password"
                type="password"
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
              <Button type="submit" className="w-full" size="lg" loading={submitting}>
                Verify Email & Activate Account
              </Button>
            </form>
          )}
        </Card>
      </div>
    </div>
  )
}
