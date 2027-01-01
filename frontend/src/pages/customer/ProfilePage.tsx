import React, { useEffect, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Phone, Save } from 'lucide-react'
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

  if (isLoading || !profile) return <LoadingScreen />

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">My Profile</h1>
        <p className="text-sm text-muted mt-0.5">Manage your personal and emergency contact details.</p>
      </div>

      <Card className="p-5 flex items-center gap-3">
        <Phone className="h-5 w-5 text-accent shrink-0" />
        <div>
          <p className="text-sm font-semibold text-white">Mobile Number: {profile.phone}</p>
          <p className="text-xs text-muted">Email: {profile.email}</p>
        </div>
      </Card>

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
