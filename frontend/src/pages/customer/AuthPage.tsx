import React, { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input } from '../../components/ui'

export const AuthPage: React.FC<{ initialMode?: 'login' | 'register' }> = ({ initialMode = 'login' }) => {
  const { login, register } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const rawRedirect = params.get('redirect') || '/dashboard'
  const redirectTo =
    rawRedirect.startsWith('/') && !rawRedirect.startsWith('//') ? rawRedirect : '/dashboard'

  const [mode, setMode] = useState<'login' | 'register' | 'reset'>(initialMode)
  const [loading, setLoading] = useState(false)

  // Login
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')

  // Register
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [regPassword, setRegPassword] = useState('')

  // Reset Password via OTP
  const [resetTarget, setResetTarget] = useState('')
  const [otpSent, setOtpSent] = useState(false)
  const [otpCode, setOtpCode] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [devOtpHint, setDevOtpHint] = useState<string | null>(null)

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const u = await login(identifier, password, 'customer')
      toast.success('Welcome back!')
      if (rawRedirect !== '/dashboard') {
        navigate(redirectTo)
      } else {
        navigate(u.has_active_membership ? '/dashboard' : '/application-status')
      }
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      await register({ full_name: fullName, email, phone, password: regPassword })
      toast.success('Account created! Submit a membership request to get started.')
      navigate(rawRedirect !== '/dashboard' ? redirectTo : '/application-status')
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleSendResetOtp = async () => {
    if (!resetTarget.trim()) return toast.error('Enter your email or mobile number.')
    setLoading(true)
    try {
      const { data } = await api.post<{ message: string; dev_otp_hint?: string | null }>('/auth/send-otp', {
        target: resetTarget,
        purpose: 'PASSWORD_RESET',
      })
      setOtpSent(true)
      setDevOtpHint(data.dev_otp_hint || null)
      toast.success(data.message)
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const handleResetConfirm = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      await api.post('/auth/reset-password', {
        target: resetTarget,
        otp_code: otpCode,
        new_password: newPassword,
      })
      toast.success('Password updated. Please sign in.')
      setMode('login')
      setOtpSent(false)
      setDevOtpHint(null)
    } catch (err) {
      toast.error(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-[75vh] flex items-center justify-center px-4 py-16">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <h1 className="text-3xl font-display font-bold text-white">
            {mode === 'login' ? 'Member Sign In' : mode === 'register' ? 'Create Your Account' : 'Reset Password'}
          </h1>
          <p className="text-sm text-muted mt-1.5">
            {mode === 'login'
              ? 'Access your membership card, renewals, and receipts.'
              : mode === 'register'
              ? 'Register with your mobile number and email to get started.'
              : 'Verify your identity using a one-time password.'}
          </p>
        </div>

        <Card className="p-6 sm:p-8">
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-obsidian border border-line mb-6">
            <button
              onClick={() => setMode('login')}
              className={`py-2 text-xs font-semibold rounded-lg transition-colors ${
                mode === 'login' ? 'bg-accent text-obsidian' : 'text-muted hover:text-white'
              }`}
            >
              Sign In
            </button>
            <button
              onClick={() => setMode('register')}
              className={`py-2 text-xs font-semibold rounded-lg transition-colors ${
                mode === 'register' ? 'bg-accent text-obsidian' : 'text-muted hover:text-white'
              }`}
            >
              Register
            </button>
          </div>

          {mode === 'login' && (
            <form onSubmit={handleLogin} className="space-y-4">
              <Input
                label="Email or Mobile Number"
                placeholder="you@example.com or 9876543210"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                required
              />
              <Input
                label="Password"
                type="password"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Sign In
              </Button>
              <button
                type="button"
                onClick={() => setMode('reset')}
                className="w-full text-center text-xs text-muted hover:text-accent transition-colors pt-1"
              >
                Forgot password? Reset with OTP
              </button>
            </form>
          )}

          {mode === 'register' && (
            <form onSubmit={handleRegister} className="space-y-4">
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
              <Input
                label="Password (min 8 characters)"
                type="password"
                minLength={8}
                placeholder="Create a strong password"
                value={regPassword}
                onChange={(e) => setRegPassword(e.target.value)}
                required
              />
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Create Account
              </Button>
            </form>
          )}

          {mode === 'reset' && (
            <form onSubmit={handleResetConfirm} className="space-y-4">
              <div className="flex gap-2 items-end">
                <Input
                  label="Email or Mobile Number"
                  placeholder="you@example.com"
                  value={resetTarget}
                  onChange={(e) => setResetTarget(e.target.value)}
                  required
                />
                <Button type="button" variant="secondary" onClick={handleSendResetOtp} loading={loading && !otpSent}>
                  Send OTP
                </Button>
              </div>
              {devOtpHint && (
                <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-xl px-3 py-2">
                  Development OTP: <strong className="font-mono">{devOtpHint}</strong>
                </div>
              )}
              {otpSent && (
                <>
                  <Input
                    label="6-digit OTP Code"
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value)}
                    required
                  />
                  <Input
                    label="New Password"
                    type="password"
                    minLength={8}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                  />
                  <Button type="submit" className="w-full" size="lg" loading={loading}>
                    Update Password
                  </Button>
                </>
              )}
              <button
                type="button"
                onClick={() => setMode('login')}
                className="w-full text-center text-xs text-muted hover:text-white"
              >
                ← Back to Sign In
              </button>
            </form>
          )}
        </Card>

        <p className="text-center text-xs text-muted">
          Gym staff or owner?{' '}
          <Link to="/admin/login" className="text-accent hover:underline">
            Open Admin Portal
          </Link>
        </p>
      </div>
    </div>
  )
}
