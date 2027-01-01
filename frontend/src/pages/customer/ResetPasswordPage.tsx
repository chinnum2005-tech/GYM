import React, { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, Eye, EyeOff, KeyRound } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input } from '../../components/ui'

export const ResetPasswordPage: React.FC = () => {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const token = (params.get('token') || '').trim()

  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (newPassword.length < 8) {
      setError('Password must be at least 8 characters long.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    setLoading(true)
    try {
      await api.post('/auth/password-reset/confirm', {
        token,
        new_password: newPassword,
      })
      setDone(true)
      toast.success('Password updated successfully. Please sign in.')
    } catch (err) {
      const msg = extractErrorMessage(err, 'Invalid or expired password reset link.')
      setError(msg)
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-[75vh] flex items-center justify-center px-4 py-16">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <h1 className="text-3xl font-display font-bold text-white">Choose a New Password</h1>
          <p className="text-sm text-muted mt-1.5">
            Enter a strong new password for your M D Fitness account.
          </p>
        </div>

        <Card className="p-6 sm:p-8 space-y-4">
          {!token && !done && (
            <div className="space-y-4 text-center">
              <AlertCircle className="h-10 w-10 text-amber-400 mx-auto" />
              <p className="text-sm text-zinc-200">
                This password reset link is missing its token. Please request a new reset email.
              </p>
              <Link to="/login?mode=forgot" className="block">
                <Button className="w-full">Request New Reset Link</Button>
              </Link>
            </div>
          )}

          {token && !done && (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider">
                <KeyRound className="h-4 w-4" /> Single-Use Reset Link
              </div>

              {error && (
                <div className="flex items-start gap-2 text-xs text-red-300 bg-red-500/10 border border-red-500/30 rounded-xl px-3 py-2.5">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              <div className="relative">
                <Input
                  label="New Password (min 8 characters)"
                  type={showPw ? 'text' : 'password'}
                  minLength={8}
                  placeholder="••••••••"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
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

              <Input
                label="Confirm New Password"
                type={showPw ? 'text' : 'password'}
                minLength={8}
                placeholder="••••••••"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />

              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Update Password
              </Button>

              <Link to="/login" className="block text-center text-xs text-muted hover:text-white pt-1">
                ← Back to Sign In
              </Link>
            </form>
          )}

          {done && (
            <div className="space-y-4 text-center">
              <CheckCircle2 className="h-10 w-10 text-emerald-400 mx-auto" />
              <div>
                <p className="text-base font-semibold text-white">Password updated!</p>
                <p className="text-xs text-muted mt-1">
                  All previous sessions were signed out for your security.
                </p>
              </div>
              <Button className="w-full" size="lg" onClick={() => navigate('/login')}>
                Member Sign In
              </Button>
              <Link to="/admin/login" className="block text-xs text-muted hover:text-accent transition-colors pt-1">
                Staff or Owner? Go to Admin Sign In →
              </Link>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
