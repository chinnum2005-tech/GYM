import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Copy, Eye, EyeOff, KeyRound, MailCheck, ShieldCheck } from 'lucide-react'
import { QRCodeCanvas } from 'qrcode.react'
import axios from 'axios'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input } from '../../components/ui'
import { Logo } from '../../components/brand/Logo'
import type { AuthResponse, TwoFactorEnableResponse, TwoFactorEnrollResponse, UserSummary } from '../../types'

type Mode = 'login' | 'register' | 'verify_email' | 'forgot' | 'verify_2fa' | 'enroll_2fa' | 'recovery_codes'

export const AuthPage: React.FC<{ initialMode?: 'login' | 'register' }> = ({ initialMode = 'login' }) => {
  const { login, completeAuth, register } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const rawRedirect = params.get('redirect') || '/dashboard'
  // Same-site paths only. Browsers read "\\" as "/", so "/\\host" would leave the site.
  const redirectTo = /^\/(?![/\\])[^\\]*$/.test(rawRedirect) ? rawRedirect : '/dashboard'
  const urlMode = params.get('mode')

  const [mode, setMode] = useState<Mode>(urlMode === 'forgot' ? 'forgot' : initialMode)
  const [loading, setLoading] = useState(false)

  // Login
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [needsVerifyPrompt, setNeedsVerifyPrompt] = useState(false)

  // Mandatory 2FA (Owner & any 2FA-enabled account)
  const [challengeToken, setChallengeToken] = useState('')
  const [twoFactorCode, setTwoFactorCode] = useState('')
  const [enrollData, setEnrollData] = useState<TwoFactorEnrollResponse | null>(null)
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([])
  const [pendingAuth, setPendingAuth] = useState<AuthResponse | null>(null)

  // Register
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [regPassword, setRegPassword] = useState('')
  const [showRegPw, setShowRegPw] = useState(false)

  // Email OTP Verification
  const [verifyEmailAddr, setVerifyEmailAddr] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [resendCooldown, setResendCooldown] = useState(0)
  const [resending, setResending] = useState(false)
  const [devOtpHint, setDevOtpHint] = useState<string | null>(null)
  const [verifiedNotice, setVerifiedNotice] = useState<string | null>(null)

  // Forgot Password (Email Link)
  const [resetEmail, setResetEmail] = useState('')
  const [resetSentMessage, setResetSentMessage] = useState<string | null>(null)
  const [devResetToken, setDevResetToken] = useState<string | null>(null)

  useEffect(() => {
    if (urlMode === 'forgot') {
      setMode('forgot')
    }
  }, [urlMode])

  useEffect(() => {
    if (resendCooldown <= 0) return
    const timer = window.setInterval(() => {
      setResendCooldown((prev) => (prev > 0 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [resendCooldown])

  const redirectAfterAuth = (user?: UserSummary | null) => {
    if (user?.role === 'OWNER' || user?.role === 'STAFF') {
      navigate('/admin', { replace: true })
      return
    }
    if (rawRedirect !== '/dashboard') {
      navigate(redirectTo)
    } else {
      navigate(user?.has_active_membership ? '/dashboard' : '/application-status')
    }
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setNeedsVerifyPrompt(false)
    setVerifiedNotice(null)
    setLoading(true)
    try {
      const res = await login(identifier, password)
      if (res.requires_2fa && res.challenge_token) {
        setChallengeToken(res.challenge_token)
        setTwoFactorCode('')
        if (res.enrollment_required) {
          const { data } = await api.post<TwoFactorEnrollResponse>('/auth/2fa/enroll', {
            challenge_token: res.challenge_token,
          })
          setEnrollData(data)
          setMode('enroll_2fa')
          toast.info('Mandatory 2FA setup required for your account.')
        } else {
          setMode('verify_2fa')
        }
        return
      }
      toast.success('Welcome back!')
      redirectAfterAuth(res.user)
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 403) {
        const detail = extractErrorMessage(err)
        if (detail.toLowerCase().includes('verify your email')) {
          setNeedsVerifyPrompt(true)
          if (identifier.includes('@')) {
            setVerifyEmailAddr(identifier.trim().toLowerCase())
          }
        }
      }
      toast.error(extractErrorMessage(err))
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
      const user = completeAuth(data)
      toast.success('2FA verified. Welcome back!')
      redirectAfterAuth(user)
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
      setMode('recovery_codes')
      toast.success('Two-factor authentication enabled!')
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Invalid authenticator code.'))
    } finally {
      setLoading(false)
    }
  }

  const finishEnrollment = () => {
    if (pendingAuth) {
      const user = completeAuth(pendingAuth)
      redirectAfterAuth(user)
    } else {
      setMode('login')
    }
  }

  const copyRecoveryCodes = () => {
    navigator.clipboard.writeText(recoveryCodes.join('\n'))
    toast.success('Recovery codes copied to clipboard.')
  }

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const res = await register({ full_name: fullName, email, phone, password: regPassword })
      if (res.requires_email_verification) {
        setVerifyEmailAddr(res.verification_email || email.trim().toLowerCase())
        setOtpCode('')
        setDevOtpHint(res.dev_otp_hint || null)
        setResendCooldown(60)
        setMode('verify_email')
        toast.success(res.message || 'Verification code sent to your email.')
        return
      }
      toast.success('Account created! Submit a membership request to get started.')
      navigate(rawRedirect !== '/dashboard' ? redirectTo : '/application-status')
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleVerifyEmail = async (e: React.FormEvent) => {
    e.preventDefault()
    const cleaned = otpCode.replace(/\D/g, '')
    if (cleaned.length !== 6) {
      toast.error('Please enter the 6-digit verification code.')
      return
    }
    setLoading(true)
    try {
      const { data } = await api.post<{ message: string }>('/auth/verify-email', {
        email: verifyEmailAddr.trim().toLowerCase(),
        code: cleaned,
      })
      const msg = data.message || 'Email verified successfully. Please sign in.'
      toast.success(msg)
      setIdentifier(verifyEmailAddr.trim().toLowerCase())
      setPassword('')
      setOtpCode('')
      setDevOtpHint(null)
      setResendCooldown(0)
      setNeedsVerifyPrompt(false)
      setVerifiedNotice(msg)
      setMode('login')
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleResendVerificationOtp = async () => {
    const target = verifyEmailAddr.trim().toLowerCase()
    if (!target || resending || resendCooldown > 0) return
    setResending(true)
    try {
      const { data } = await api.post<{ message: string; dev_otp_hint?: string | null }>(
        '/auth/resend-verification-otp',
        { email: target }
      )
      setOtpCode('')
      setDevOtpHint(data.dev_otp_hint || null)
      setResendCooldown(60)
      toast.success(data.message)
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setResending(false)
    }
  }

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const target = resetEmail.trim().toLowerCase()
    if (!target) return toast.error('Please enter your email address.')
    setLoading(true)
    try {
      const { data } = await api.post<{ message: string; dev_reset_token?: string | null }>(
        '/auth/password-reset/request',
        { email: target }
      )
      setResetSentMessage(data.message)
      setDevResetToken(data.dev_reset_token || null)
      toast.success(data.message)
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-[75vh] flex items-center justify-center px-4 py-16">
      <div className="w-full max-w-md space-y-6">
        <div className="flex justify-center">
          <Logo name="MD Fitness" subtitle="Membership Portal" size="md" />
        </div>
        <div className="text-center">
          <h1 className="text-3xl font-display font-bold text-white">
            {mode === 'login'
              ? 'Sign In'
              : mode === 'register'
              ? 'Create Your Account'
              : mode === 'verify_email'
              ? 'Verify Your Email'
              : mode === 'verify_2fa'
              ? 'Two-Factor Verification'
              : mode === 'enroll_2fa'
              ? 'Set Up Mandatory 2FA'
              : mode === 'recovery_codes'
              ? 'Save Recovery Codes'
              : 'Reset Password'}
          </h1>
          <p className="text-sm text-muted mt-1.5">
            {mode === 'login'
              ? 'Sign in with your account email or mobile number.'
              : mode === 'register'
              ? 'Register with your email and mobile number to get started.'
              : mode === 'verify_email'
              ? 'Enter the 6-digit code sent to your email to activate your account.'
              : mode === 'verify_2fa'
              ? 'Enter the 6-digit code from your authenticator app or a recovery code.'
              : mode === 'enroll_2fa'
              ? 'Scan the QR code with your authenticator app to protect your owner account.'
              : mode === 'recovery_codes'
              ? 'Store these single-use recovery codes somewhere safe.'
              : 'Enter your email and we will send a single-use reset link.'}
          </p>
        </div>

        <Card className="p-6 sm:p-8">
          {(mode === 'login' || mode === 'register') && (
            <div className="grid grid-cols-2 gap-1 p-1 rounded-2xl bg-surface-2 border border-line mb-6">
              <button
                type="button"
                onClick={() => {
                  setMode('login')
                  setNeedsVerifyPrompt(false)
                }}
                className={`py-2.5 text-xs font-bold rounded-xl transition-all duration-200 ${
                  mode === 'login' ? 'btn-primary-themed' : 'text-muted hover:text-fg'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('register')
                  setNeedsVerifyPrompt(false)
                }}
                className={`py-2.5 text-xs font-bold rounded-xl transition-all duration-200 ${
                  mode === 'register' ? 'btn-primary-themed' : 'text-muted hover:text-fg'
                }`}
              >
                Register
              </button>
            </div>
          )}

          {mode === 'login' && (
            <form onSubmit={handleLogin} className="space-y-4 animate-fade-in">
              {verifiedNotice && (
                <div className="flex items-center gap-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 rounded-xl px-3 py-2.5">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  <span>{verifiedNotice}</span>
                </div>
              )}
              <Input
                label="Email or Mobile Number"
                placeholder="you@example.com or 9876543210"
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
              {needsVerifyPrompt && (
                <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-xl px-3 py-2.5 flex items-center justify-between gap-2">
                  <span>Email verification required.</span>
                  <button
                    type="button"
                    onClick={() => {
                      setMode('verify_email')
                      setOtpCode('')
                    }}
                    className="font-semibold underline hover:text-amber-200 shrink-0"
                  >
                    Verify Email
                  </button>
                </div>
              )}
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Sign In
              </Button>
              <button
                type="button"
                onClick={() => {
                  setResetSentMessage(null)
                  setDevResetToken(null)
                  if (identifier.includes('@')) setResetEmail(identifier.trim().toLowerCase())
                  setMode('forgot')
                }}
                className="w-full text-center text-xs font-medium text-muted hover:text-accent transition-colors pt-1"
              >
                Forgot password?
              </button>
            </form>
          )}

          {mode === 'register' && (
            <form onSubmit={handleRegister} className="space-y-4 animate-fade-in">
              <Input
                label="Full Name"
                placeholder="Aarav Sharma"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
              <Input
                label="Email Address"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <Input
                label="Mobile Number"
                placeholder="9876543210"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
              <div className="relative">
                <Input
                  label="Password (min 8 characters)"
                  type={showRegPw ? 'text' : 'password'}
                  minLength={8}
                  placeholder="Create a strong password"
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  className="pr-10"
                  required
                />
                <button
                  type="button"
                  aria-label={showRegPw ? 'Hide password' : 'Show password'}
                  onClick={() => setShowRegPw((v) => !v)}
                  className="absolute right-3 top-[33px] text-muted hover:text-fg transition-colors"
                >
                  {showRegPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Create Account
              </Button>
            </form>
          )}

          {mode === 'verify_email' && (
            <form onSubmit={handleVerifyEmail} className="space-y-4 animate-fade-in">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <MailCheck className="h-4 w-4" /> Email Verification
              </div>
              <Input
                label="Email Address"
                type="email"
                placeholder="you@example.com"
                value={verifyEmailAddr}
                onChange={(e) => setVerifyEmailAddr(e.target.value)}
                required
              />
              {devOtpHint && (
                <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-xl px-3 py-2">
                  Dev OTP (SMTP not configured): <strong className="font-mono">{devOtpHint}</strong>
                </div>
              )}
              <Input
                label="6-Digit Verification Code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                placeholder="123456"
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                required
              />
              <Button type="submit" className="w-full" size="lg" loading={loading} disabled={otpCode.length !== 6}>
                Verify Email
              </Button>
              <Button
                type="button"
                variant="secondary"
                className="w-full"
                onClick={handleResendVerificationOtp}
                loading={resending}
                disabled={resendCooldown > 0 || !verifyEmailAddr.trim()}
              >
                {resendCooldown > 0 ? `Resend Code (${resendCooldown}s)` : 'Resend Code'}
              </Button>
              <button
                type="button"
                onClick={() => {
                  setMode('login')
                  setDevOtpHint(null)
                }}
                className="w-full text-center text-xs text-muted hover:text-white pt-1"
              >
                ← Back to Sign In
              </button>
            </form>
          )}

          {mode === 'forgot' && (
            <div className="space-y-4 animate-fade-in">
              {resetSentMessage ? (
                <div className="space-y-4 text-center">
                  <CheckCircle2 className="h-10 w-10 text-emerald-400 mx-auto" />
                  <p className="text-sm text-zinc-200">{resetSentMessage}</p>
                  <p className="text-xs text-muted">
                    Check your inbox (and spam folder). The link expires in 30 minutes and works once.
                  </p>
                  {devResetToken && (
                    <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-xl px-3 py-2 text-left break-all">
                      Dev Reset Link (SMTP not configured):{' '}
                      <Link
                        to={`/reset-password?token=${encodeURIComponent(devResetToken)}`}
                        className="underline font-mono"
                      >
                        /reset-password?token={devResetToken.slice(0, 12)}...
                      </Link>
                    </div>
                  )}
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    onClick={() => {
                      setResetSentMessage(null)
                      setDevResetToken(null)
                      setMode('login')
                    }}
                  >
                    Back to Sign In
                  </Button>
                </div>
              ) : (
                <form onSubmit={handleForgotSubmit} className="space-y-4">
                  <Input
                    label="Registered Email Address"
                    type="email"
                    placeholder="you@example.com"
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    required
                  />
                  <Button type="submit" className="w-full" size="lg" loading={loading}>
                    Send Reset Link
                  </Button>
                  <button
                    type="button"
                    onClick={() => setMode('login')}
                    className="w-full text-center text-xs text-muted hover:text-white pt-1"
                  >
                    ← Back to Sign In
                  </button>
                </form>
              )}
            </div>
          )}

          {mode === 'verify_2fa' && (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <KeyRound className="h-4 w-4" /> Authenticator Verification
              </div>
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
                  Verify &amp; Continue
                </Button>
                <button
                  type="button"
                  onClick={() => {
                    setMode('login')
                    setTwoFactorCode('')
                  }}
                  className="w-full text-xs text-muted hover:text-white transition-colors"
                >
                  Back to sign in
                </button>
              </form>
            </div>
          )}

          {mode === 'enroll_2fa' && enrollData && (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <ShieldCheck className="h-4 w-4" /> Mandatory 2FA Setup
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
                  Activate 2FA &amp; Sign In
                </Button>
              </form>
            </div>
          )}

          {mode === 'recovery_codes' && (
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
                I Saved My Codes — Continue
              </Button>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
