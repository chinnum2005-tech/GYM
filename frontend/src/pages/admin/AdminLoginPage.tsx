import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Copy, Eye, EyeOff, KeyRound, ShieldCheck } from 'lucide-react'
import { QRCodeCanvas } from 'qrcode.react'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { api, extractErrorMessage } from '../../lib/api'
import { Logo } from '../../components/brand/Logo'
import { Button, Card, Input } from '../../components/ui'
import { ThemeSwitcher } from '../../components/ui/ThemeSwitcher'
import type { AuthResponse, TwoFactorEnableResponse, TwoFactorEnrollResponse } from '../../types'

type Step = 'credentials' | 'verify_2fa' | 'enroll_2fa' | 'recovery_codes'

export const AdminLoginPage: React.FC = () => {
  const { login, completeAuth } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()

  const [step, setStep] = useState<Step>('credentials')
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [challengeToken, setChallengeToken] = useState('')
  const [twoFactorCode, setTwoFactorCode] = useState('')
  const [enrollData, setEnrollData] = useState<TwoFactorEnrollResponse | null>(null)
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([])
  const [pendingAuth, setPendingAuth] = useState<AuthResponse | null>(null)
  const [loading, setLoading] = useState(false)

  const handleCredentialsSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const res = await login(identifier, password, 'admin')
      if (res.requires_2fa && res.challenge_token) {
        setChallengeToken(res.challenge_token)
        if (res.enrollment_required) {
          const { data } = await api.post<TwoFactorEnrollResponse>('/auth/2fa/enroll', {
            challenge_token: res.challenge_token,
          })
          setEnrollData(data)
          setStep('enroll_2fa')
          toast.info('Mandatory 2FA setup required for your account.')
        } else {
          setStep('verify_2fa')
        }
        return
      }
      toast.success('Signed in to Admin Console.')
      navigate('/admin')
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Invalid admin credentials.'))
    } finally {
      setLoading(false)
    }
  }

  const handleVerify2FA = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const { data } = await api.post<AuthResponse>('/auth/2fa/verify', {
        challenge_token: challengeToken,
        code: twoFactorCode.trim(),
      })
      completeAuth(data)
      toast.success('2FA verified. Welcome back!')
      navigate('/admin')
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Invalid authenticator or recovery code.'))
    } finally {
      setLoading(false)
    }
  }

  const handleEnable2FA = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const { data } = await api.post<TwoFactorEnableResponse>('/auth/2fa/enable', {
        challenge_token: challengeToken,
        code: twoFactorCode.trim(),
      })
      setRecoveryCodes(data.recovery_codes)
      setPendingAuth(data.auth || null)
      setStep('recovery_codes')
      toast.success('Two-factor authentication enabled!')
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Invalid authenticator code.'))
    } finally {
      setLoading(false)
    }
  }

  const finishEnrollment = () => {
    if (pendingAuth) {
      completeAuth(pendingAuth)
      navigate('/admin')
    } else {
      setStep('credentials')
    }
  }

  const copyRecoveryCodes = () => {
    navigator.clipboard.writeText(recoveryCodes.join('\n'))
    toast.success('Recovery codes copied to clipboard.')
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 relative">
      <div className="absolute top-4 right-4 sm:top-6 sm:right-6">
        <ThemeSwitcher />
      </div>
      <div className="w-full max-w-md space-y-6 animate-fade-up">
        <div className="flex flex-col items-center text-center">
          <Logo name="MD Fitness" subtitle="Admin & Staff Console" />
          <p className="text-sm text-muted mt-3">
            Authorized gym personnel only. Protected by mandatory Owner 2FA and RBAC.
          </p>
        </div>

        <Card className="p-6 sm:p-8">
          {step === 'credentials' && (
            <>
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider mb-5">
                <ShieldCheck className="h-4 w-4" /> Secure Role-Based Access
              </div>
              <form onSubmit={handleCredentialsSubmit} className="space-y-4">
                <Input
                  label="Email or Mobile Number"
                  placeholder="owner@mdfitness.gym"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  required
                />
                <div className="relative">
                  <Input
                    label="Password"
                    type={showPw ? 'text' : 'password'}
                    placeholder="••••••••"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="pr-10"
                    required
                  />
                  <button
                    type="button"
                    aria-label={showPw ? 'Hide password' : 'Show password'}
                    onClick={() => setShowPw((v) => !v)}
                    className="absolute right-3 top-[33px] text-muted hover:text-fg transition-colors"
                  >
                    {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                <Button type="submit" className="w-full" size="lg" loading={loading}>
                  Sign In to Admin Portal
                </Button>
                <Link
                  to="/login?mode=forgot"
                  className="block w-full text-center text-xs font-medium text-muted hover:text-accent transition-colors pt-1"
                >
                  Forgot password?
                </Link>
              </form>
            </>
          )}

          {step === 'verify_2fa' && (
            <>
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider mb-3">
                <KeyRound className="h-4 w-4" /> Two-Factor Verification
              </div>
              <p className="text-xs text-muted mb-5">
                Enter the 6-digit code from your authenticator app, or a single-use recovery code.
              </p>
              <form onSubmit={handleVerify2FA} className="space-y-4">
                <Input
                  label="Authenticator / Recovery Code"
                  placeholder="123456 or ABCD-EFGH"
                  value={twoFactorCode}
                  onChange={(e) => setTwoFactorCode(e.target.value)}
                  autoFocus
                  required
                />
                <Button type="submit" className="w-full" size="lg" loading={loading}>
                  Verify & Continue
                </Button>
                <button
                  type="button"
                  onClick={() => {
                    setStep('credentials')
                    setTwoFactorCode('')
                  }}
                  className="w-full text-xs text-muted hover:text-white transition-colors"
                >
                  Back to sign in
                </button>
              </form>
            </>
          )}

          {step === 'enroll_2fa' && enrollData && (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <ShieldCheck className="h-4 w-4" /> Set Up Mandatory 2FA
              </div>
              <p className="text-xs text-muted">
                Scan this QR code with Google Authenticator, Authy, or 1Password, then enter the 6-digit code to activate 2FA.
              </p>
              <div className="bg-white rounded-xl p-4 flex justify-center">
                <QRCodeCanvas value={enrollData.otpauth_uri} size={180} />
              </div>
              <div className="rounded-lg bg-obsidian/80 border border-line p-3 text-center">
                <p className="text-[10px] uppercase text-muted tracking-wider mb-1">Manual Setup Key</p>
                <p className="font-mono text-xs text-accent break-all select-all">{enrollData.secret}</p>
              </div>
              <form onSubmit={handleEnable2FA} className="space-y-3">
                <Input
                  label="6-Digit Authenticator Code"
                  placeholder="123456"
                  value={twoFactorCode}
                  onChange={(e) => setTwoFactorCode(e.target.value)}
                  required
                />
                <Button type="submit" className="w-full" size="lg" loading={loading}>
                  Activate 2FA & Sign In
                </Button>
              </form>
            </div>
          )}

          {step === 'recovery_codes' && (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-emerald-400 font-semibold uppercase tracking-wider">
                <ShieldCheck className="h-4 w-4" /> Save Recovery Codes
              </div>
              <p className="text-xs text-muted">
                These single-use codes are shown <strong className="text-white">only once</strong>. Store them securely offline in case you lose access to your authenticator app.
              </p>
              <div className="grid grid-cols-2 gap-2 rounded-xl bg-obsidian border border-line p-3 font-mono text-xs text-white">
                {recoveryCodes.map((code) => (
                  <div key={code} className="px-2 py-1 rounded bg-surface border border-line text-center">
                    {code}
                  </div>
                ))}
              </div>
              <Button variant="secondary" className="w-full" onClick={copyRecoveryCodes}>
                <Copy className="h-4 w-4" /> Copy All Codes
              </Button>
              <Button className="w-full" size="lg" onClick={finishEnrollment}>
                I Saved My Codes — Enter Console
              </Button>
            </div>
          )}
        </Card>

        <div className="text-center">
          <Link to="/" className="text-xs text-muted hover:text-accent transition-colors">
            ← Back to Customer Website
          </Link>
        </div>
      </div>
    </div>
  )
}
