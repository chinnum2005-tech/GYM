import React, { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Save, ShieldCheck, AlertTriangle } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input, LoadingScreen, Select, Textarea } from '../../components/ui'
import type { GymSettings, RenewalPolicy } from '../../types'

export const AdminSettings: React.FC = () => {
  const toast = useToast()
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['admin-settings'],
    queryFn: async () => (await api.get<GymSettings>('/admin/settings')).data,
  })

  const [form, setForm] = useState<Partial<GymSettings>>({})
  const [facilitiesText, setFacilitiesText] = useState('')

  useEffect(() => {
    if (data) {
      setForm(data)
      setFacilitiesText((data.facilities || []).join('\n'))
    }
  }, [data])

  const saveMut = useMutation({
    mutationFn: async () => {
      const payload = {
        gym_name: form.gym_name,
        tagline: form.tagline,
        about_text: form.about_text,
        address: form.address,
        city: form.city,
        phone: form.phone,
        email: form.email,
        website_url: form.website_url?.trim() || null,
        google_maps_embed_url: form.google_maps_embed_url?.trim() || null,
        facilities: facilitiesText.split('\n').map((s) => s.trim()).filter(Boolean),
        upi_instructions: form.upi_instructions,
        cash_instructions: form.cash_instructions,
        renewal_policy: form.renewal_policy,
        tax_enabled: form.tax_enabled,
        tax_name: form.tax_name,
        tax_rate: Number(form.tax_rate) || 0,
        allow_coupon_stacking: form.allow_coupon_stacking,
      }
      return (await api.put<GymSettings>('/admin/settings', payload)).data
    },
    onSuccess: () => {
      toast.success('Gym settings saved & synced to Customer Portal.')
      qc.invalidateQueries({ queryKey: ['admin-settings'] })
      qc.invalidateQueries({ queryKey: ['settings-public'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  if (isLoading || !data) return <LoadingScreen />

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Gym Settings</h1>
        <p className="text-sm text-muted mt-0.5">Configure branding, location, offline payment instructions, tax, and renewal rules.</p>
      </div>

      <Card className="p-5 flex items-center justify-between gap-4 border-accent/20">
        <div className="flex items-start gap-3">
          {data.online_payment_enabled ? (
            <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0 mt-0.5" />
          ) : (
            <AlertTriangle className="h-5 w-5 text-amber-300 shrink-0 mt-0.5" />
          )}
          <div>
            <p className="text-sm font-semibold text-white">
              Razorpay Online Payments: {data.online_payment_enabled ? 'Configured' : 'Not Configured'}
            </p>
            <p className="text-xs text-muted mt-0.5">
              {data.online_payment_enabled
                ? `Active Key ID: ${data.razorpay_key_id} (secret keys are never exposed to the frontend).`
                : 'Set RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and RAZORPAY_WEBHOOK_SECRET in backend/.env to enable online payments.'}
            </p>
          </div>
        </div>
        <ShieldCheck className="h-5 w-5 text-accent shrink-0" />
      </Card>

      <form
        className="space-y-6"
        onSubmit={(e) => {
          e.preventDefault()
          saveMut.mutate()
        }}
      >
        <Card className="p-6 space-y-4">
          <h3 className="text-base font-display font-semibold text-white">Gym Identity & Contact</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Gym Name" value={form.gym_name || ''} onChange={(e) => setForm({ ...form, gym_name: e.target.value })} required />
            <Input label="Tagline" value={form.tagline || ''} onChange={(e) => setForm({ ...form, tagline: e.target.value })} />
            <Input label="Phone" value={form.phone || ''} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            <Input label="Email" type="email" value={form.email || ''} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            <Input label="Address" value={form.address || ''} onChange={(e) => setForm({ ...form, address: e.target.value })} />
            <Input label="City" value={form.city || ''} onChange={(e) => setForm({ ...form, city: e.target.value })} />
          </div>
          <Textarea label="About the Gym" rows={3} value={form.about_text || ''} onChange={(e) => setForm({ ...form, about_text: e.target.value })} />
          <Input
            label="Google Maps Embed URL (optional iframe src)"
            placeholder="https://www.google.com/maps/embed?..."
            value={form.google_maps_embed_url || ''}
            onChange={(e) => setForm({ ...form, google_maps_embed_url: e.target.value })}
          />
          <Textarea
            label="Gym Facilities (one per line)"
            rows={4}
            value={facilitiesText}
            onChange={(e) => setFacilitiesText(e.target.value)}
          />
        </Card>

        <Card className="p-6 space-y-4">
          <h3 className="text-base font-display font-semibold text-white">Membership, Renewal & Tax Policies</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Renewal Policy"
              value={form.renewal_policy || 'STACK_AFTER_EXPIRY'}
              onChange={(e) => setForm({ ...form, renewal_policy: e.target.value as RenewalPolicy })}
            >
              <option value="STACK_AFTER_EXPIRY">Extend after current expiry date</option>
              <option value="START_ON_PAYMENT">Start immediately on payment</option>
            </Select>
            <div className="flex items-end gap-4 pb-2">
              <label className="flex items-center gap-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={!!form.tax_enabled}
                  onChange={(e) => setForm({ ...form, tax_enabled: e.target.checked })}
                  className="accent-accent"
                />
                Enable Tax (GST)
              </label>
              <label className="flex items-center gap-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={!!form.allow_coupon_stacking}
                  onChange={(e) => setForm({ ...form, allow_coupon_stacking: e.target.checked })}
                  className="accent-accent"
                />
                Allow Coupon Stacking
              </label>
            </div>
            {form.tax_enabled && (
              <>
                <Input label="Tax Label" value={form.tax_name || 'GST'} onChange={(e) => setForm({ ...form, tax_name: e.target.value })} />
                <Input label="Tax Rate (%)" type="number" step="0.01" min={0} max={50} value={String(form.tax_rate ?? 0)} onChange={(e) => setForm({ ...form, tax_rate: e.target.value })} />
              </>
            )}
          </div>
          <Textarea label="Cash at Gym Instructions" rows={2} value={form.cash_instructions || ''} onChange={(e) => setForm({ ...form, cash_instructions: e.target.value })} />
          <Textarea label="UPI at Gym Instructions" rows={2} value={form.upi_instructions || ''} onChange={(e) => setForm({ ...form, upi_instructions: e.target.value })} />
        </Card>

        <Button type="submit" size="lg" loading={saveMut.isPending}>
          <Save className="h-4 w-4" /> Save Settings
        </Button>
      </form>
    </div>
  )
}
