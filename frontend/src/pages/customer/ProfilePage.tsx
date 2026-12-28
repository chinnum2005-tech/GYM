import React, { useEffect, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CheckCircle2, Save, ShieldCheck } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input, LoadingScreen, Select } from '../../components/ui'
import type { CustomerProfile } from '../../types'

export const ProfilePage: React.FC = () => {
  const { refreshUser } = useAuth()
  const toast = useToast()
  const { data: profile, isLoading, refetch } = useQuery({
    queryKey: ['my-profile'],
    queryFn: async () => (await api.get<CustomerProfile>('/customers/me')).data,
  })

  const [form, setForm] = useState<Partial<CustomerProfile>>({})
  const [otpSent, setOtpSent] = useState(false)
  const [otpCode, setOtpCode] = useState('')
  const [devHint, setDevHint] = useState<string | null>(null)

  useEffect(() => {
    if (profile) setForm(profile)
  }, [profile])

  const saveMut = useMutation({
    mutationFn: async () =>
      (
        await api.put<CustomerProfile>('/customers/me', {
          full_name: form.full_name,
          date_of_birth: form.date_of_birth || null,
          gender: form.gender || null,
          address: form.address || null,
          emergency_contact_name: form.emergency_contact_name || null,
          emergency_contact_phone: form.emergency_contact_phone || null,
          fitness_goal: form.fitness_goal || null,
        })
      ).data,
    onSuccess: async () => {
      toast.success('Profile updated successfully.')
      await refetch()
      await refreshUser()
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const sendOtp = async () => {
    if (!profile) return
    try {
      const { data } = await api.post<{ message: string; dev_otp_hint?: string | null }>('/auth/send-otp', {
        target: profile.phone,
        purpose: 'VERIFY_MOBILE',
      })
      setOtpSent(true)
      setDevHint(data.dev_otp_hint || null)
      toast.success(data.message)
    } catch (err) {
      toast.error(extractErrorMessage(err))
    }
  }

  const verifyOtp = async () => {
    if (!profile) return
    try {
      await api.post('/auth/verify-otp', {
        target: profile.phone,
        code: otpCode,
        purpose: 'VERIFY_MOBILE',
      })
      toast.success('Mobile number verified!')
      setOtpSent(false)
      setDevHint(null)
      await refetch()
      await refreshUser()
    } catch (err) {
      toast.error(extractErrorMessage(err))
    }
  }

  if (isLoading || !profile) return <LoadingScreen />

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">My Profile</h1>
        <p className="text-sm text-muted mt-0.5">Manage your personal and emergency contact details.</p>
      </div>

      <Card className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          {profile.is_mobile_verified ? (
            <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
          ) : (
            <ShieldCheck className="h-5 w-5 text-amber-300 shrink-0" />
          )}
          <div>
            <p className="text-sm font-semibold text-white">
              Mobile Number: {profile.phone}{' '}
              <span className={profile.is_mobile_verified ? 'text-emerald-400 text-xs' : 'text-amber-300 text-xs'}>
                ({profile.is_mobile_verified ? 'Verified' : 'Unverified'})
              </span>
            </p>
            <p className="text-xs text-muted">Email: {profile.email}</p>
          </div>
        </div>
        {!profile.is_mobile_verified && !otpSent && (
          <Button variant="secondary" size="sm" onClick={sendOtp}>Verify via OTP</Button>
        )}
      </Card>

      {otpSent && (
        <Card className="p-5 space-y-3 border-accent/30">
          {devHint && (
            <p className="text-xs text-amber-300">
              Dev OTP Hint: <strong className="font-mono">{devHint}</strong>
            </p>
          )}
          <div className="flex gap-2 items-end">
            <Input label="Enter 6-digit OTP" value={otpCode} onChange={(e) => setOtpCode(e.target.value)} />
            <Button onClick={verifyOtp}>Verify</Button>
          </div>
        </Card>
      )}

      <Card className="p-6">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            saveMut.mutate()
          }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Full Name" value={form.full_name || ''} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
            <Input label="Date of Birth" type="date" value={form.date_of_birth || ''} onChange={(e) => setForm({ ...form, date_of_birth: e.target.value })} />
            <Select label="Gender" value={form.gender || ''} onChange={(e) => setForm({ ...form, gender: e.target.value })}>
              <option value="">Select</option>
              <option value="Male">Male</option>
              <option value="Female">Female</option>
              <option value="Non-binary">Non-binary</option>
              <option value="Prefer not to say">Prefer not to say</option>
            </Select>
            <Input label="Fitness Goal (optional)" placeholder="Fat loss, strength, endurance..." value={form.fitness_goal || ''} onChange={(e) => setForm({ ...form, fitness_goal: e.target.value })} />
            <Input label="Emergency Contact Name" value={form.emergency_contact_name || ''} onChange={(e) => setForm({ ...form, emergency_contact_name: e.target.value })} />
            <Input label="Emergency Contact Phone" value={form.emergency_contact_phone || ''} onChange={(e) => setForm({ ...form, emergency_contact_phone: e.target.value })} />
          </div>
          <Input label="Residential Address" value={form.address || ''} onChange={(e) => setForm({ ...form, address: e.target.value })} />
          <div className="pt-2">
            <Button type="submit" loading={saveMut.isPending}>
              <Save className="h-4 w-4" /> Save Profile
            </Button>
          </div>
        </form>
      </Card>
    </div>
  )
}
