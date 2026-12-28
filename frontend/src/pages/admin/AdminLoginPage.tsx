import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ShieldCheck } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { extractErrorMessage } from '../../lib/api'
import { Logo } from '../../components/brand/Logo'
import { Button, Card, Input } from '../../components/ui'

export const AdminLoginPage: React.FC = () => {
  const { login } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      await login(identifier, password, 'admin')
      toast.success('Signed in to Admin Console.')
      navigate('/admin')
    } catch (err) {
      toast.error(extractErrorMessage(err, 'Invalid admin credentials.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-obsidian flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <Logo name="Apex Iron Gym" subtitle="Admin & Staff Console" />
          <p className="text-sm text-muted mt-3">Authorized gym personnel only. Customer accounts cannot access this portal.</p>
        </div>

        <Card className="p-6 sm:p-8">
          <div className="flex items-center gap-2 text-xs text-accent font-semibold uppercase tracking-wider mb-5">
            <ShieldCheck className="h-4 w-4" /> Secure Role-Based Access
          </div>
          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              label="Email or Mobile Number"
              placeholder="owner@apexiron.gym"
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
              Sign In to Admin Portal
            </Button>
          </form>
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
