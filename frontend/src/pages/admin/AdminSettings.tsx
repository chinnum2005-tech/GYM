import React, { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Plus, QrCode, Save, Trash2, Upload } from 'lucide-react'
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
  const [hoursRows, setHoursRows] = useState<Array<{ day: string; time: string }>>([])
  const [qrFile, setQrFile] = useState<File | null>(null)
  const [upiId, setUpiId] = useState('')
  const [upiPayee, setUpiPayee] = useState('')
  const [qrPreviewUrl, setQrPreviewUrl] = useState<string | null>(null)

  useEffect(() => {
    if (data) {
      setForm(data)
      setFacilitiesText((data.facilities || []).join('\n'))
      const entries = Object.entries(data.operating_hours || {})
      setHoursRows(
        entries.length > 0
          ? entries.map(([day, time]) => ({ day, time: String(time) }))
          : [{ day: 'Monday - Friday', time: '05:30 AM – 10:30 PM' }]
      )
      setUpiId(data.upi_id || '')
      setUpiPayee(data.upi_payee_name || data.gym_name || '')
    }
  }, [data])

  // Load authenticated QR preview blob when configured
  useEffect(() => {
    let active = true
    let objectUrl: string | null = null
    if (data?.upi_qr_configured) {
      api
        .get('/admin/settings/upi-qr', { responseType: 'blob' })
        .then((resp) => {
          if (!active) return
          objectUrl = URL.createObjectURL(resp.data)
          setQrPreviewUrl(objectUrl)
        })
        .catch(() => {
          if (active) setQrPreviewUrl(null)
        })
    } else {
      setQrPreviewUrl(null)
    }
    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [data?.upi_qr_configured, data?.upi_qr_updated_at])

  const uploadQrMut = useMutation({
    mutationFn: async () => {
      if (!qrFile) throw new Error('Choose a PNG, JPEG, or WEBP QR image first.')
      const fd = new FormData()
      fd.append('file', qrFile)
      fd.append('upi_id', upiId.trim())
      fd.append('upi_payee_name', upiPayee.trim())
      const { data: updated } = await api.post<GymSettings>('/admin/settings/upi-qr', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      return updated
    },
    onSuccess: () => {
      setQrFile(null)
      toast.success('UPI QR code uploaded and saved securely.')
      qc.invalidateQueries({ queryKey: ['admin-settings'] })
      qc.invalidateQueries({ queryKey: ['settings-public'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const saveMut = useMutation({
    mutationFn: async () => {
      const operating_hours: Record<string, string> = {}
      for (const row of hoursRows) {
        const k = row.day.trim()
        const v = row.time.trim()
        if (k && v) operating_hours[k] = v
      }
      const payload = {
        gym_name: form.gym_name,
        tagline: form.tagline,
        about_text: form.about_text,
        logo_url: form.logo_url?.trim() || null,
        address: form.address,
        city: form.city,
        phone: form.phone,
        email: form.email,
        website_url: form.website_url?.trim() || null,
        operating_hours,
        google_maps_embed_url: form.google_maps_embed_url?.trim() || null,
        facilities: facilitiesText.split('\n').map((s) => s.trim()).filter(Boolean),
        upi_instructions: form.upi_instructions,
        cash_instructions: form.cash_instructions,
        upi_id: upiId.trim() || null,
        upi_payee_name: upiPayee.trim() || null,
        renewal_policy: form.renewal_policy,
        tax_enabled: form.tax_enabled,
        tax_name: form.tax_name,
        tax_rate: Number(form.tax_rate) || 0,
        allow_coupon_stacking: form.allow_coupon_stacking,
        currency_symbol: form.currency_symbol?.trim() || '₹',
      }
      return (await api.put<GymSettings>('/admin/settings', payload)).data
    },
    onSuccess: () => {
      toast.success('Gym settings saved & synced to Member Portal.')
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
        <p className="text-sm text-muted mt-0.5">
          Manage branding, Owner UPI QR code for manual payments, policies, and location.
        </p>
      </div>

      {/* Owner UPI QR Code Upload Card */}
      <Card className="p-6 space-y-5 border-accent/25">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <QrCode className="h-5 w-5 text-accent shrink-0 mt-0.5" />
            <div>
              <h3 className="text-base font-display font-semibold text-white">
                Owner UPI QR Code (Direct Manual Payments)
              </h3>
              <p className="text-xs text-muted mt-0.5">
                Upload the gym owner&apos;s UPI QR code (PNG, JPEG, or WEBP, max 5 MB). It is only shared with members when you approve &amp; send it from Payment Requests.
              </p>
            </div>
          </div>
          {data.upi_qr_configured ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-400 font-semibold px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30">
              <CheckCircle2 className="h-3.5 w-3.5" /> QR Uploaded
            </span>
          ) : (
            <span className="text-xs text-amber-300 font-semibold px-2.5 py-1 rounded-full bg-amber-500/10 border border-amber-500/30">
              Not Uploaded Yet
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-start">
          <div className="flex flex-col items-center justify-center rounded-xl border border-line bg-obsidian/70 p-4 min-h-[190px]">
            {qrPreviewUrl ? (
              <img
                src={qrPreviewUrl}
                alt="Owner UPI QR Code"
                className="max-h-44 rounded-lg bg-white p-2 object-contain"
              />
            ) : (
              <div className="text-center text-muted text-xs space-y-2">
                <QrCode className="h-10 w-10 mx-auto opacity-40" />
                <p>No QR code uploaded</p>
              </div>
            )}
          </div>

          <div className="md:col-span-2 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                label="UPI ID (optional display)"
                placeholder="mdfitness@okaxis"
                value={upiId}
                onChange={(e) => setUpiId(e.target.value)}
              />
              <Input
                label="Payee Name"
                placeholder="MD Fitness"
                value={upiPayee}
                onChange={(e) => setUpiPayee(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-muted mb-1.5">
                Upload / Replace QR Image (PNG, JPEG, WEBP — max 5 MB)
              </label>
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => setQrFile(e.target.files?.[0] || null)}
                className="block w-full text-xs text-muted file:mr-3 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-accent file:text-obsidian hover:file:bg-accent/90 cursor-pointer"
              />
            </div>
            <Button
              type="button"
              onClick={() => uploadQrMut.mutate()}
              loading={uploadQrMut.isPending}
              disabled={!qrFile}
            >
              <Upload className="h-4 w-4" /> Upload UPI QR Code
            </Button>
          </div>
        </div>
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
            <Input
              label="Website URL (optional)"
              type="url"
              placeholder="https://mdfitness.gym"
              value={form.website_url || ''}
              onChange={(e) => setForm({ ...form, website_url: e.target.value })}
            />
            <Input
              label="Logo URL (optional)"
              type="url"
              placeholder="https://.../logo.png"
              value={form.logo_url || ''}
              onChange={(e) => setForm({ ...form, logo_url: e.target.value })}
            />
          </div>
          <Textarea label="About the Gym" rows={3} value={form.about_text || ''} onChange={(e) => setForm({ ...form, about_text: e.target.value })} />
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-medium text-muted">Operating Hours</label>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setHoursRows((rows) => [...rows, { day: '', time: '' }])}
              >
                <Plus className="h-3.5 w-3.5" /> Add Row
              </Button>
            </div>
            <div className="space-y-2">
              {hoursRows.map((row, idx) => (
                <div key={idx} className="flex flex-col sm:flex-row gap-2">
                  <input
                    className="flex-1 rounded-xl bg-obsidian border border-line px-3.5 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
                    placeholder="e.g. Monday - Friday"
                    value={row.day}
                    onChange={(e) =>
                      setHoursRows((rows) => rows.map((r, i) => (i === idx ? { ...r, day: e.target.value } : r)))
                    }
                  />
                  <input
                    className="flex-1 rounded-xl bg-obsidian border border-line px-3.5 py-2 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70"
                    placeholder="e.g. 05:30 AM – 10:30 PM"
                    value={row.time}
                    onChange={(e) =>
                      setHoursRows((rows) => rows.map((r, i) => (i === idx ? { ...r, time: e.target.value } : r)))
                    }
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    title="Remove row"
                    onClick={() => setHoursRows((rows) => rows.filter((_, i) => i !== idx))}
                  >
                    <Trash2 className="h-4 w-4 text-red-400" />
                  </Button>
                </div>
              ))}
            </div>
          </div>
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
              <option value="START_ON_PAYMENT">Start immediately on approval</option>
            </Select>
            <Input
              label="Currency Symbol"
              maxLength={8}
              placeholder="₹"
              value={form.currency_symbol || '₹'}
              onChange={(e) => setForm({ ...form, currency_symbol: e.target.value })}
            />
            <div className="flex items-center gap-4 sm:col-span-2">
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
          <Textarea label="UPI QR Payment Instructions" rows={2} value={form.upi_instructions || ''} onChange={(e) => setForm({ ...form, upi_instructions: e.target.value })} />
          <Textarea label="Cash at Gym Instructions" rows={2} value={form.cash_instructions || ''} onChange={(e) => setForm({ ...form, cash_instructions: e.target.value })} />
        </Card>

        <Button type="submit" size="lg" loading={saveMut.isPending}>
          <Save className="h-4 w-4" /> Save Settings
        </Button>
      </form>
    </div>
  )
}
