import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, Edit2, Plus, Power } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatINR } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, Modal, Select, StatusBadge, Textarea } from '../../components/ui'
import { getCategoryLabel, PLAN_CATEGORY_OPTIONS } from '../../lib/planCategories'
import type { Plan } from '../../types'

interface PlanForm {
  id?: string
  name: string
  category: string
  description: string
  duration_days: string
  original_price: string
  offer_price: string
  admission_fee: string
  facilities_text: string
  is_featured: boolean
  is_active: boolean
  sort_order: string
}

const emptyForm: PlanForm = {
  name: '',
  category: 'STRENGTH',
  description: '',
  duration_days: '30',
  original_price: '',
  offer_price: '',
  admission_fee: '500',
  facilities_text: 'Full strength & free weights floor\nLocker rooms & showers',
  is_featured: false,
  is_active: true,
  sort_order: '0',
}

export const AdminPlans: React.FC = () => {
  const { hasPermission } = useAuth()
  const canManagePlans = hasPermission('manage_membership_plans')
  const toast = useToast()
  const qc = useQueryClient()
  const [modalOpen, setModalOpen] = useState(false)
  const [form, setForm] = useState<PlanForm>(emptyForm)

  const { data: plans, isLoading } = useQuery({
    queryKey: ['admin-plans'],
    queryFn: async () => (await api.get<Plan[]>('/admin/plans')).data,
  })

  const saveMut = useMutation({
    mutationFn: async (f: PlanForm) => {
      const facilities = f.facilities_text
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean)
      const payload = {
        name: f.name,
        category: f.category,
        description: f.description,
        duration_days: Number(f.duration_days),
        original_price: Number(f.original_price),
        offer_price: f.offer_price.trim() ? Number(f.offer_price) : null,
        admission_fee: f.admission_fee.trim() ? Number(f.admission_fee) : 0,
        clear_offer_price: !f.offer_price.trim(),
        facilities,
        is_featured: f.is_featured,
        is_active: f.is_active,
        sort_order: Number(f.sort_order) || 0,
      }
      if (f.id) return (await api.put(`/admin/plans/${f.id}`, payload)).data
      return (await api.post('/admin/plans', payload)).data
    },
    onSuccess: () => {
      toast.success('Plan saved & synced to Customer Portal instantly!')
      setModalOpen(false)
      qc.invalidateQueries({ queryKey: ['admin-plans'] })
      qc.invalidateQueries({ queryKey: ['plans'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const patchStatusMut = useMutation({
    mutationFn: async ({ id, is_active, is_archived }: { id: string; is_active?: boolean; is_archived?: boolean }) =>
      (await api.patch(`/admin/plans/${id}/status`, { is_active, is_archived })).data,
    onSuccess: () => {
      toast.success('Plan status updated.')
      qc.invalidateQueries({ queryKey: ['admin-plans'] })
      qc.invalidateQueries({ queryKey: ['plans'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const openEdit = (p: Plan) => {
    setForm({
      id: p.id,
      name: p.name,
      category: p.category || 'GENERAL',
      description: p.description,
      duration_days: String(p.duration_days),
      original_price: String(p.original_price),
      offer_price: p.offer_price != null ? String(p.offer_price) : '',
      admission_fee: String(p.admission_fee ?? '0'),
      facilities_text: (p.facilities || []).join('\n'),
      is_featured: p.is_featured,
      is_active: p.is_active,
      sort_order: String(p.sort_order),
    })
    setModalOpen(true)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Membership Plans & Pricing</h1>
          <p className="text-sm text-muted mt-0.5">
            Changes sync immediately to the Customer Portal. Historical purchases keep their original price snapshot.
          </p>
        </div>
        {canManagePlans && (
          <Button
            onClick={() => {
              setForm(emptyForm)
              setModalOpen(true)
            }}
          >
            <Plus className="h-4 w-4" /> Create Plan
          </Button>
        )}
      </div>

      {isLoading ? (
        <LoadingScreen />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {plans?.map((p) => (
            <Card key={p.id} className={`p-5 flex flex-col justify-between ${p.is_archived ? 'opacity-60' : ''}`}>
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-lg font-display font-bold text-white">{p.name}</h3>
                    <p className="text-xs text-muted">
                      {getCategoryLabel(p.category)} • {p.duration_days} Days
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <StatusBadge
                      status={p.is_archived ? 'CANCELLED' : p.is_active ? 'ACTIVE' : 'PENDING'}
                      label={p.is_archived ? 'Archived' : p.is_active ? 'Active' : 'Inactive'}
                    />
                    {p.is_featured && (
                      <span className="text-[10px] font-bold text-accent uppercase tracking-wider">Featured</span>
                    )}
                  </div>
                </div>

                <div className="mt-4 flex items-baseline gap-2.5">
                  <span className="text-3xl font-display font-bold text-accent tabular-nums">
                    {formatINR(p.effective_price)}
                  </span>
                  {Number(p.discount_amount) > 0 && (
                    <>
                      <span className="text-sm text-muted line-through tabular-nums">
                        {formatINR(p.original_price)}
                      </span>
                      <span className="text-xs font-semibold text-emerald-400">
                        {p.discount_percentage}% OFF
                      </span>
                    </>
                  )}
                </div>
                <p className="text-[11px] text-muted mt-1 tabular-nums">
                  {Number(p.admission_fee) > 0
                    ? `+ ${formatINR(p.admission_fee)} admission fee • Total ${formatINR(p.total_with_admission)}`
                    : 'No admission fee'}
                </p>

                <p className="text-xs text-muted mt-3 leading-relaxed">{p.description}</p>
                <ul className="mt-4 space-y-1.5 text-xs text-white/85">
                  {p.facilities?.map((f, i) => (
                    <li key={i} className="flex items-center gap-2">
                      <span className="h-1.5 w-1.5 rounded-full bg-accent shrink-0" />
                      {f}
                    </li>
                  ))}
                </ul>
              </div>

              {canManagePlans && !p.is_archived && (
                <div className="mt-5 pt-4 border-t border-line flex flex-wrap gap-2">
                  <Button variant="secondary" size="sm" onClick={() => openEdit(p)}>
                    <Edit2 className="h-3.5 w-3.5" /> Edit
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => patchStatusMut.mutate({ id: p.id, is_active: !p.is_active })}
                  >
                    <Power className="h-3.5 w-3.5" /> {p.is_active ? 'Deactivate' : 'Activate'}
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => {
                      if (window.confirm(`Archive "${p.name}"? Existing memberships stay intact, and it will be hidden from new purchases.`)) {
                        patchStatusMut.mutate({ id: p.id, is_archived: true })
                      }
                    }}
                  >
                    <Archive className="h-3.5 w-3.5" /> Archive
                  </Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={form.id ? 'Edit Membership Plan' : 'Create Membership Plan'}
        subtitle="Price updates apply to new purchases immediately."
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            saveMut.mutate(form)
          }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Plan Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            <Select
              label="Category"
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
            >
              {PLAN_CATEGORY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>
          </div>
          <Textarea
            label="Description"
            rows={2}
            value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })}
          />
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Input
              label="Duration (Days)"
              type="number"
              min={1}
              value={form.duration_days}
              onChange={(e) => setForm({ ...form, duration_days: e.target.value })}
              required
            />
            <Input
              label="Plan Price (₹)"
              type="number"
              min={0}
              step="0.01"
              value={form.original_price}
              onChange={(e) => setForm({ ...form, original_price: e.target.value })}
              required
            />
            <Input
              label="Admission Fee (₹)"
              type="number"
              min={0}
              step="0.01"
              value={form.admission_fee}
              onChange={(e) => setForm({ ...form, admission_fee: e.target.value })}
            />
            <Input
              label="Offer Price (₹)"
              type="number"
              min={0}
              step="0.01"
              placeholder="Optional"
              value={form.offer_price}
              onChange={(e) => setForm({ ...form, offer_price: e.target.value })}
            />
          </div>
          <Textarea
            label="Facilities Included (one per line)"
            rows={4}
            value={form.facilities_text}
            onChange={(e) => setForm({ ...form, facilities_text: e.target.value })}
          />
          <div className="grid grid-cols-2 gap-3 items-center">
            <Input
              label="Sort Order"
              type="number"
              value={form.sort_order}
              onChange={(e) => setForm({ ...form, sort_order: e.target.value })}
            />
            <div className="flex items-center gap-4 pt-5 text-xs">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.is_featured}
                  onChange={(e) => setForm({ ...form, is_featured: e.target.checked })}
                  className="accent-accent"
                />
                Featured
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.is_active}
                  onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
                  className="accent-accent"
                />
                Active
              </label>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" type="button" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button type="submit" loading={saveMut.isPending}>Save Plan</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
