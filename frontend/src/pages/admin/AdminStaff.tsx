import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, UserCog } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { formatDateTime } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, Modal, Select, StatusBadge } from '../../components/ui'
import type { StaffMember, UserRole } from '../../types'

export const AdminStaff: React.FC = () => {
  const toast = useToast()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<UserRole>('STAFF')
  const [designation, setDesignation] = useState('Front Desk Staff')

  const { data: staff, isLoading } = useQuery({
    queryKey: ['admin-staff'],
    queryFn: async () => (await api.get<StaffMember[]>('/admin/staff')).data,
  })

  const createMut = useMutation({
    mutationFn: async () =>
      (await api.post('/admin/staff', { full_name: fullName, email, phone, password, role, designation })).data,
    onSuccess: () => {
      toast.success('Staff account created.')
      setOpen(false)
      setFullName(''); setEmail(''); setPhone(''); setPassword('')
      qc.invalidateQueries({ queryKey: ['admin-staff'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const toggleMut = useMutation({
    mutationFn: async (s: StaffMember) =>
      (await api.put(`/admin/staff/${s.id}`, { is_active: !s.is_active })).data,
    onSuccess: () => {
      toast.success('Staff account status updated.')
      qc.invalidateQueries({ queryKey: ['admin-staff'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Staff & Permissions</h1>
          <p className="text-sm text-muted mt-0.5">Manage Owner and Staff accounts with strict role-based permissions.</p>
        </div>
        <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add Staff</Button>
      </div>

      <Card className="overflow-hidden">
        {isLoading ? (
          <LoadingScreen />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Name</th>
                  <th className="text-left px-5 py-3">Contact</th>
                  <th className="text-left px-5 py-3">Designation</th>
                  <th className="text-left px-5 py-3">Role</th>
                  <th className="text-left px-5 py-3">Last Login</th>
                  <th className="text-left px-5 py-3">Status</th>
                  <th className="text-right px-5 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {staff?.map((s) => (
                  <tr key={s.id} className="hover:bg-white/[0.02]">
                    <td className="px-5 py-3 font-medium text-white flex items-center gap-2">
                      <UserCog className="h-4 w-4 text-accent" /> {s.full_name}
                    </td>
                    <td className="px-5 py-3 text-xs text-muted">
                      <div>{s.email}</div>
                      <div>{s.phone}</div>
                    </td>
                    <td className="px-5 py-3 text-xs text-white/90">{s.designation}</td>
                    <td className="px-5 py-3">
                      <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-accent/15 text-accent border border-accent/30">
                        {s.role}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-xs text-muted">{formatDateTime(s.last_login_at)}</td>
                    <td className="px-5 py-3">
                      <StatusBadge status={s.is_active ? 'ACTIVE' : 'CANCELLED'} label={s.is_active ? 'Active' : 'Disabled'} />
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Button variant={s.is_active ? 'danger' : 'outline'} size="sm" onClick={() => toggleMut.mutate(s)}>
                        {s.is_active ? 'Disable' : 'Enable'}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title="Create Staff / Owner Account">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            createMut.mutate()
          }}
        >
          <Input label="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
          <div className="grid grid-cols-2 gap-3">
            <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            <Input label="Mobile" value={phone} onChange={(e) => setPhone(e.target.value)} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
              <option value="STAFF">Staff (Limited)</option>
              <option value="OWNER">Owner / Admin (Full)</option>
            </Select>
            <Input label="Designation" value={designation} onChange={(e) => setDesignation(e.target.value)} required />
          </div>
          <Input label="Temporary Password (min 8 chars)" type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" loading={createMut.isPending}>Create Account</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
