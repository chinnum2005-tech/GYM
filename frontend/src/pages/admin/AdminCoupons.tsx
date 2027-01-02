import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgePercent, Edit2, Plus } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { formatDate, formatINR, humanizeEnum } from '../../lib/format'
import { Button, Card, EmptyState, Input, LoadingScreen, Modal, Select, StatusBadge } from '../../components/ui'
import type { Coupon, DiscountType } from '../../types'

export const AdminCoupons: React.FC = () => {
  const { hasPermission } = useAuth()
  const canManageDiscounts = hasPermission('manage_discounts')
  const toast = useToast()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Coupon | null>(null)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [type, setType] = useState<DiscountType>('PERCENTAGE')
  const [value, setValue] = useState('20')
  const [startDate, setStartDate] = useState(new Date().toISOString().slice(0, 10))
  const [endDate, setEndDate] = useState(new Date(Date.now() + 30 * 86400_000).toISOString().slice(0, 10))
  const [maxLimit, setMaxLimit] = useState('')
  const [perCustomer, setPerCustomer] = useState('1')
  const [minPurchase, setMinPurchase] = useState('0')
  const [isActive, setIsActive] = useState(true)

  const { data: coupons, isLoading } = useQuery({
    queryKey: ['admin-coupons'],
    queryFn: async () => (await api.get<Coupon[]>('/admin/coupons')).data,
  })

  const saveMut = useMutation({
    mutationFn: async () => {
      const payload = {
        code: code.trim() ? code.trim().toUpperCase() : null,
        name,
        discount_type: type,
        discount_value: Number(value),
        start_date: `${startDate}T00:00:00Z`,
        end_date: `${endDate}T23:59:59Z`,
        max_usage_limit: maxLimit ? Number(maxLimit) : null,
        per_customer_limit: Number(perCustomer) || 1,
        min_purchase_amount: Number(minPurchase) || 0,
        is_active: isActive,
      }
      if (editing) return (await api.put(`/admin/coupons/${editing.id}`, payload)).data
      return (await api.post('/admin/coupons', payload)).data
    },
    onSuccess: () => {
      toast.success(editing ? 'Discount updated.' : 'Discount coupon created.')
      setOpen(false)
      qc.invalidateQueries({ queryKey: ['admin-coupons'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const openCreate = () => {
    setEditing(null)
    setCode('')
    setName('')
    setType('PERCENTAGE')
    setValue('20')
    setStartDate(new Date().toISOString().slice(0, 10))
    setEndDate(new Date(Date.now() + 30 * 86400_000).toISOString().slice(0, 10))
    setMaxLimit('')
    setPerCustomer('1')
    setMinPurchase('0')
    setIsActive(true)
    setOpen(true)
  }

  const openEdit = (c: Coupon) => {
    setEditing(c)
    setCode(c.code || '')
    setName(c.name)
    setType(c.discount_type)
    setValue(String(c.discount_value))
    setStartDate(c.start_date.slice(0, 10))
    setEndDate(c.end_date.slice(0, 10))
    setMaxLimit(c.max_usage_limit != null ? String(c.max_usage_limit) : '')
    setPerCustomer(String(c.per_customer_limit))
    setMinPurchase(String(c.min_purchase_amount))
    setIsActive(c.is_active)
    setOpen(true)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Discounts & Coupons</h1>
          <p className="text-sm text-muted mt-0.5">All discount validation and pricing happens strictly on the backend.</p>
        </div>
        {canManageDiscounts && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" /> Create Discount
          </Button>
        )}
      </div>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : !coupons?.length ? (
          <EmptyState
            icon={<BadgePercent className="h-5 w-5" />}
            title="No coupons created yet"
            description="Create percentage, fixed amount, or special price offers with validity dates and usage limits."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Code</th>
                  <th className="text-left px-5 py-3">Name</th>
                  <th className="text-left px-5 py-3">Offer</th>
                  <th className="text-left px-5 py-3">Validity</th>
                  <th className="text-left px-5 py-3">Usage</th>
                  <th className="text-left px-5 py-3">Status</th>
                  {canManageDiscounts && <th className="text-right px-5 py-3">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {coupons.map((c) => (
                  <tr key={c.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3 font-mono font-semibold text-accent">{c.code || 'AUTO'}</td>
                    <td className="px-5 py-3 text-white">{c.name}</td>
                    <td className="px-5 py-3 text-xs text-white/90">
                      {c.discount_type === 'PERCENTAGE'
                        ? `${c.discount_value}% OFF`
                        : `${humanizeEnum(c.discount_type)}: ${formatINR(c.discount_value)}`}
                    </td>
                    <td className="px-5 py-3 text-xs text-muted">
                      {formatDate(c.start_date)} – {formatDate(c.end_date)}
                    </td>
                    <td className="px-5 py-3 text-xs text-muted tabular-nums">
                      {c.used_count} / {c.max_usage_limit ?? '∞'}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={c.is_active ? 'ACTIVE' : 'CANCELLED'} label={c.is_active ? 'Active' : 'Inactive'} />
                    </td>
                    {canManageDiscounts && (
                      <td className="px-5 py-3 text-right">
                        <Button variant="ghost" size="sm" onClick={() => openEdit(c)}>
                          <Edit2 className="h-3.5 w-3.5" /> Edit
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title={editing ? 'Edit Coupon' : 'Create Discount / Coupon'}>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            saveMut.mutate()
          }}
        >
          <div className="grid grid-cols-2 gap-3">
            <Input label="Coupon Code" placeholder="SAVE20" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
            <Input label="Display Name" placeholder="New Year 20% Off" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Select label="Discount Type" value={type} onChange={(e) => setType(e.target.value as DiscountType)}>
              <option value="PERCENTAGE">Percentage (%)</option>
              <option value="FIXED_AMOUNT">Fixed Amount (₹)</option>
              <option value="SPECIAL_PRICE">Special Offer Price (₹)</option>
            </Select>
            <Input label="Discount Value" type="number" step="0.01" min={0} value={value} onChange={(e) => setValue(e.target.value)} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Input label="Start Date" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
            <Input label="End Date" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Input label="Max Total Uses" type="number" min={1} placeholder="Unlimited" value={maxLimit} onChange={(e) => setMaxLimit(e.target.value)} />
            <Input label="Per Customer Limit" type="number" min={1} value={perCustomer} onChange={(e) => setPerCustomer(e.target.value)} />
            <Input label="Min Purchase (₹)" type="number" min={0} value={minPurchase} onChange={(e) => setMinPurchase(e.target.value)} />
          </div>
          <label className="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} className="accent-accent" />
            Coupon Active
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" type="button" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" loading={saveMut.isPending}>Save Discount</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
