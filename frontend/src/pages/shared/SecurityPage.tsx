import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  Copy,
  KeyRound,
  LogOut,
  Mail,
  Monitor,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { usePublicSettings } from '../../lib/hooks'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDateTime } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, Select } from '../../components/ui'
import type { AuthResponse, SessionItem, TwoFactorEnableResponse } from '../../types'

interface ContactChangeReqResponse {
  request_id: string
  message: string
  expires_in_seconds: number
  dev_code_hint?: string | null
}

export const SecurityPage: React.FC = () => {
  const { user, isOwner, completeAuth, refreshUser, logoutAll } = useAuth()
  const { data: gym } = usePublicSettings()
  const smsOtpEnabled = Boolean(gym?.sms_otp_enabled)
  const toast = useToast()
  const qc = useQueryClient()
  const navigate = useNavigate()

  // 1. Change Password
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  // 2. Change Email / Mobile
  const [contactType, setContactType] = useState<'email' | 'phone'>('email')
  const [newContactValue, setNewContactValue] = useState('')
  const [contactPassword, setContactPassword] = useState('')
  const [contactTotp, setContactTotp] = useState('')
  const [pendingChangeId, setPendingChangeId] = useState<string | null>(null)
  const [pendingChangeMsg, setPendingChangeMsg] = useState<string | null>(null)
  const [contactDevCode, setContactDevCode] = useState<string | null>(null)
  const [contactCode, setContactCode] = useState('')

  // 3. Regenerate 2FA Recovery Codes (only for totp_enabled accounts — NEVER allow disabling 2FA)
  const [rcPassword, setRcPassword] = useState('')
  const [rcTotp, setRcTotp] = useState('')
  const [newRecoveryCodes, setNewRecoveryCodes] = useState<string[] | null>(null)

  const { data: sessions = [], isLoading: sessionsLoading } = useQuery({
    queryKey: ['my-sessions'],
    queryFn: async () => (await api.get<SessionItem[]>('/auth/sessions')).data,
  })

  const changePwMut = useMutation({
    mutationFn: async () => {
      if (newPassword !== confirmPassword) {
        throw new Error('New password and confirmation do not match.')
      }
      const { data } = await api.post<AuthResponse>('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      })
      return data
    },
    onSuccess: (data) => {
      if (data.access_token && data.user) {
        completeAuth(data)
      }
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      qc.invalidateQueries({ queryKey: ['my-sessions'] })
      toast.success('Password updated. All other sessions have been signed out.')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const effectiveContactType: 'email' | 'phone' = smsOtpEnabled ? contactType : 'email'

  const requestContactMut = useMutation({
    mutationFn: async () => {
      const { data } = await api.post<ContactChangeReqResponse>('/auth/change-contact/request', {
        contact_type: effectiveContactType,
        new_value: newContactValue.trim(),
        current_password: contactPassword,
        totp_code: isOwner && user?.totp_enabled ? contactTotp.trim() : undefined,
      })
      return data
    },
    onSuccess: (data) => {
      setPendingChangeId(data.request_id)
      setPendingChangeMsg(data.message)
      setContactDevCode(data.dev_code_hint || null)
      setContactCode('')
      toast.success(data.message)
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const confirmContactMut = useMutation({
    mutationFn: async () => {
      if (!pendingChangeId) throw new Error('No pending contact change request.')
      const { data } = await api.post('/auth/change-contact/confirm', {
        request_id: pendingChangeId,
        code: contactCode.trim(),
      })
      return data
    },
    onSuccess: async () => {
      setPendingChangeId(null)
      setPendingChangeMsg(null)
      setContactDevCode(null)
      setContactCode('')
      setNewContactValue('')
      setContactPassword('')
      setContactTotp('')
      await refreshUser()
      qc.invalidateQueries({ queryKey: ['my-profile'] })
      toast.success(`Your ${effectiveContactType} has been updated and verified.`)
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const revokeSessionMut = useMutation({
    mutationFn: async (sessionId: string) => api.delete(`/auth/sessions/${sessionId}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['my-sessions'] })
      toast.success('Session revoked.')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const regenRecoveryMut = useMutation({
    mutationFn: async () => {
      const { data } = await api.post<TwoFactorEnableResponse>('/auth/2fa/recovery-codes/regenerate', {
        current_password: rcPassword,
        code: rcTotp.trim(),
      })
      return data
    },
    onSuccess: (data) => {
      setNewRecoveryCodes(data.recovery_codes)
      setRcPassword('')
      setRcTotp('')
      toast.success('New recovery codes generated. Previous codes are now invalid.')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const handleLogoutAll = async () => {
    if (!window.confirm('Sign out from all active devices including this one?')) return
    await logoutAll()
    navigate('/login')
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Account Security</h1>
        <p className="text-sm text-muted mt-0.5">
          Manage your password, verified contact details, active sessions
          {user?.totp_enabled ? ', and 2FA recovery codes' : ''}.
        </p>
      </div>

      {/* 1. Change Password */}
      <Card className="p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <KeyRound className="h-5 w-5 text-accent" />
          <div>
            <h2 className="text-base font-display font-semibold text-white">Change Password</h2>
            <p className="text-xs text-muted">Changing your password signs out all other active devices.</p>
          </div>
        </div>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            changePwMut.mutate()
          }}
        >
          <Input
            label="Current Password"
            type="password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="New Password (min 8 characters)"
              type="password"
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              required
            />
            <Input
              label="Confirm New Password"
              type="password"
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
          </div>
          <Button type="submit" loading={changePwMut.isPending}>
            Update Password
          </Button>
        </form>
      </Card>

      {/* 2. Change Email or Mobile Number */}
      <Card className="p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <Mail className="h-5 w-5 text-accent" />
          <div>
            <h2 className="text-base font-display font-semibold text-white">
              {smsOtpEnabled ? 'Change Email or Mobile Number' : 'Change Email Address'}
            </h2>
            <p className="text-xs text-muted">
              Current email: <strong className="text-white/90">{user?.email}</strong>
              {smsOtpEnabled && (
                <>
                  {' '}• Current mobile: <strong className="text-white/90">{user?.phone}</strong>
                </>
              )}
            </p>
          </div>
        </div>

        {!pendingChangeId ? (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              requestContactMut.mutate()
            }}
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {smsOtpEnabled && (
                <Select
                  label="What would you like to change?"
                  value={contactType}
                  onChange={(e) => {
                    setContactType(e.target.value as 'email' | 'phone')
                    setNewContactValue('')
                  }}
                >
                  <option value="email">Email Address</option>
                  <option value="phone">Mobile Number</option>
                </Select>
              )}
              <Input
                label={effectiveContactType === 'email' ? 'New Email Address' : 'New Mobile Number'}
                type={effectiveContactType === 'email' ? 'email' : 'tel'}
                placeholder={effectiveContactType === 'email' ? 'you@example.com' : '9876543210'}
                value={newContactValue}
                onChange={(e) => setNewContactValue(e.target.value)}
                required
              />
              <Input
                label="Current Password"
                type="password"
                value={contactPassword}
                onChange={(e) => setContactPassword(e.target.value)}
                required
              />
              {isOwner && user?.totp_enabled && (
                <Input
                  label="Authenticator 2FA Code"
                  placeholder="6-digit TOTP code"
                  value={contactTotp}
                  onChange={(e) => setContactTotp(e.target.value)}
                  required
                />
              )}
            </div>
            <Button type="submit" variant="secondary" loading={requestContactMut.isPending}>
              Send Verification Code
            </Button>
          </form>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              confirmContactMut.mutate()
            }}
          >
            <div className="rounded-xl bg-accent/10 border border-accent/30 p-3 text-xs text-white/90">
              {pendingChangeMsg || 'Enter the verification code sent to your new contact.'}
            </div>
            {contactDevCode && (
              <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-200">
                Development code hint (no live provider configured):{' '}
                <span className="font-mono font-bold text-white">{contactDevCode}</span>
              </div>
            )}
            <Input
              label="Verification Code"
              placeholder="Enter 6-digit code"
              value={contactCode}
              onChange={(e) => setContactCode(e.target.value)}
              required
            />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" loading={confirmContactMut.isPending}>
                <CheckCircle2 className="h-4 w-4" /> Verify &amp; Update
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setPendingChangeId(null)
                  setPendingChangeMsg(null)
                  setContactDevCode(null)
                  setContactCode('')
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}
      </Card>

      {/* 3. Active Sessions */}
      <Card className="p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Monitor className="h-5 w-5 text-accent" />
            <div>
              <h2 className="text-base font-display font-semibold text-white">Active Sessions</h2>
              <p className="text-xs text-muted">Review devices currently signed into your account.</p>
            </div>
          </div>
          <Button variant="danger" size="sm" onClick={handleLogoutAll}>
            <LogOut className="h-3.5 w-3.5" /> Sign Out All Devices
          </Button>
        </div>

        {sessionsLoading ? (
          <LoadingScreen label="Loading active sessions..." />
        ) : sessions.length === 0 ? (
          <p className="text-xs text-muted">No active sessions found.</p>
        ) : (
          <div className="space-y-2.5">
            {sessions.map((s) => (
              <div
                key={s.id}
                className="p-3.5 rounded-xl bg-obsidian border border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold text-white truncate max-w-md">
                      {s.user_agent || 'Unknown device'}
                    </span>
                    {s.is_current && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                        This device
                      </span>
                    )}
                  </div>
                  <p className="text-muted">
                    IP: <span className="font-mono">{s.ip_address || '—'}</span> • Signed in {formatDateTime(s.created_at)}
                  </p>
                  <p className="text-[11px] text-muted/80">Expires {formatDateTime(s.expires_at)}</p>
                </div>
                {!s.is_current && (
                  <Button
                    variant="danger"
                    size="sm"
                    loading={revokeSessionMut.isPending}
                    onClick={() => revokeSessionMut.mutate(s.id)}
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Revoke
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* 4. 2FA Recovery Codes (only for accounts with 2FA enabled; NO disable option) */}
      {user?.totp_enabled && (
        <Card className="p-6 space-y-4 border-accent/25">
          <div className="flex items-start gap-2.5">
            <ShieldCheck className="h-5 w-5 text-accent shrink-0 mt-0.5" />
            <div>
              <h2 className="text-base font-display font-semibold text-white">
                Two-Factor Authentication Recovery Codes
              </h2>
              <p className="text-xs text-muted mt-0.5">
                {isOwner
                  ? 'Two-factor authentication is mandatory for the Owner account and cannot be disabled. '
                  : 'Two-factor authentication is enabled on your account. '}
                Generating a new batch invalidates all previous recovery codes.
              </p>
            </div>
          </div>

          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              regenRecoveryMut.mutate()
            }}
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label="Current Password"
                type="password"
                value={rcPassword}
                onChange={(e) => setRcPassword(e.target.value)}
                required
              />
              <Input
                label="Current 6-Digit Authenticator Code"
                placeholder="123456"
                value={rcTotp}
                onChange={(e) => setRcTotp(e.target.value)}
                required
              />
            </div>
            <Button type="submit" variant="secondary" loading={regenRecoveryMut.isPending}>
              Regenerate Recovery Codes
            </Button>
          </form>

          {newRecoveryCodes && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-semibold text-amber-200">
                  Save these single-use recovery codes somewhere safe:
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    navigator.clipboard.writeText(newRecoveryCodes.join('\n'))
                    toast.success('Recovery codes copied.')
                  }}
                >
                  <Copy className="h-3.5 w-3.5" /> Copy
                </Button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                {newRecoveryCodes.map((code) => (
                  <code
                    key={code}
                    className="rounded-lg bg-obsidian border border-line px-2.5 py-1.5 text-center font-mono text-xs text-white"
                  >
                    {code}
                  </code>
                ))}
              </div>
            </div>
          )}
        </Card>
      )}
    </div>
  )
}
