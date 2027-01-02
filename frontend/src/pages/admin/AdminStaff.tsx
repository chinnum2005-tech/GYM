import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, LogOut, Mail, Plus, RefreshCw, ShieldCheck, UserCog, XCircle } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { formatDateTime } from '../../lib/format'
import { Button, Card, Input, LoadingScreen, Modal, StatusBadge } from '../../components/ui'
import type { PermissionItem, StaffInvitation, StaffMember } from '../../types'

export const AdminStaff: React.FC = () => {
  const toast = useToast()
  const qc = useQueryClient()
  const [tab, setTab] = useState<'staff' | 'invites'>('staff')

  const [inviteOpen, setInviteOpen] = useState(false)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [designation, setDesignation] = useState('Front Desk Staff')
  const [selectedPerms, setSelectedPerms] = useState<string[]>(['view_dashboard', 'view_customers'])
  const [latestDevLink, setLatestDevLink] = useState<string | null>(null)

  const [permTarget, setPermTarget] = useState<StaffMember | null>(null)
  const [editPerms, setEditPerms] = useState<string[]>([])

  const { data: permissions } = useQuery({
    queryKey: ['admin-permissions'],
    queryFn: async () => (await api.get<PermissionItem[]>('/admin/permissions')).data,
  })
  const { data: staff, isLoading } = useQuery({
    queryKey: ['admin-staff'],
    queryFn: async () => (await api.get<StaffMember[]>('/admin/staff')).data,
  })
  const { data: invitations } = useQuery({
    queryKey: ['admin-staff-invitations'],
    queryFn: async () => (await api.get<StaffInvitation[]>('/admin/staff/invitations')).data,
  })

  const toggleKey = (list: string[], setList: (v: string[]) => void, key: string) => {
    setList(list.includes(key) ? list.filter((k) => k !== key) : [...list, key])
  }

  const inviteMut = useMutation({
    mutationFn: async () =>
      (
        await api.post<StaffInvitation>('/admin/staff/invitations', {
          full_name: fullName,
          email,
          phone: phone.trim() || undefined,
          designation,
          permission_keys: selectedPerms,
          expires_hours: 48,
        })
      ).data,
    onSuccess: (res) => {
      toast.success(`Invitation sent to ${res.email}!`)
      setLatestDevLink(res.dev_invite_url || null)
      setInviteOpen(false)
      setFullName('')
      setEmail('')
      setPhone('')
      setTab('invites')
      qc.invalidateQueries({ queryKey: ['admin-staff-invitations'] })
      qc.invalidateQueries({ queryKey: ['admin-dashboard'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const revokeMut = useMutation({
    mutationFn: async (id: string) => api.post(`/admin/staff/invitations/${id}/revoke`),
    onSuccess: () => {
      toast.info('Invitation revoked.')
      qc.invalidateQueries({ queryKey: ['admin-staff-invitations'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const resendMut = useMutation({
    mutationFn: async (id: string) => (await api.post<StaffInvitation>(`/admin/staff/invitations/${id}/resend`)).data,
    onSuccess: (res) => {
      toast.success('Fresh invitation link generated & sent.')
      setLatestDevLink(res.dev_invite_url || null)
      qc.invalidateQueries({ queryKey: ['admin-staff-invitations'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const updatePermsMut = useMutation({
    mutationFn: async () =>
      (
        await api.put<StaffMember>(`/admin/staff/${permTarget!.id}/permissions`, {
          permission_keys: editPerms,
        })
      ).data,
    onSuccess: () => {
      toast.success('Permissions updated immediately!')
      setPermTarget(null)
      qc.invalidateQueries({ queryKey: ['admin-staff'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const toggleActiveMut = useMutation({
    mutationFn: async (s: StaffMember) => (await api.put(`/admin/staff/${s.id}`, { is_active: !s.is_active })).data,
    onSuccess: () => {
      toast.success('Staff account status updated & active sessions refreshed.')
      qc.invalidateQueries({ queryKey: ['admin-staff'] })
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const forceLogoutMut = useMutation({
    mutationFn: async (staffId: string) =>
      (await api.post<{ message: string }>(`/admin/staff/${staffId}/revoke-sessions`)).data,
    onSuccess: (res) => {
      toast.success(res.message || 'All active sessions revoked.')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Staff & Permissions</h1>
          <p className="text-sm text-muted mt-0.5">
            One dedicated OWNER account invites staff via secure single-use email links and controls all 18 permissions.
          </p>
        </div>
        <Button onClick={() => setInviteOpen(true)}>
          <Plus className="h-4 w-4" /> Invite Staff
        </Button>
      </div>

      {latestDevLink && (
        <Card className="p-4 border-amber-500/30 bg-amber-500/10 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
          <div className="space-y-1 min-w-0">
            <p className="text-amber-200 font-semibold">Development Invitation Link (SMTP not configured):</p>
            <p className="font-mono text-white/90 truncate">{latestDevLink}</p>
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              navigator.clipboard.writeText(latestDevLink)
              toast.success('Invite link copied!')
            }}
          >
            <Copy className="h-3.5 w-3.5" /> Copy
          </Button>
        </Card>
      )}

      <div className="flex gap-2">
        <button
          onClick={() => setTab('staff')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold border transition-colors ${
            tab === 'staff' ? 'bg-accent text-obsidian border-accent' : 'bg-surface text-muted border-line hover:text-white'
          }`}
        >
          Active & Disabled Staff ({staff?.length || 0})
        </button>
        <button
          onClick={() => setTab('invites')}
          className={`px-4 py-2 rounded-xl text-xs font-semibold border transition-colors ${
            tab === 'invites' ? 'bg-accent text-obsidian border-accent' : 'bg-surface text-muted border-line hover:text-white'
          }`}
        >
          Invitations ({invitations?.length || 0})
        </button>
      </div>

      {tab === 'staff' ? (
        <Card className="overflow-hidden">
          {isLoading ? (
            <LoadingScreen />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                  <tr>
                    <th className="text-left px-5 py-3">Member</th>
                    <th className="text-left px-5 py-3">Role / Title</th>
                    <th className="text-left px-5 py-3">Granted Permissions</th>
                    <th className="text-left px-5 py-3">Last Login</th>
                    <th className="text-left px-5 py-3">Status</th>
                    <th className="text-right px-5 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {staff?.map((s) => (
                    <tr key={s.id} className="hover:bg-white/[0.02]">
                      <td className="px-5 py-3">
                        <div className="font-medium text-white flex items-center gap-2">
                          <UserCog className="h-4 w-4 text-accent" /> {s.full_name}
                        </div>
                        <div className="text-xs text-muted">{s.email} • {s.phone}</div>
                      </td>
                      <td className="px-5 py-3">
                        <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-accent/15 text-accent border border-accent/30">
                          {s.role}
                        </span>
                        <div className="text-xs text-muted mt-1">{s.designation}</div>
                      </td>
                      <td className="px-5 py-3 text-xs text-muted">
                        {s.role === 'OWNER' ? (
                          <span className="text-emerald-400 font-semibold">All 18 Permissions (Super Admin)</span>
                        ) : (
                          <span>{s.permissions?.length || 0} permission(s) granted</span>
                        )}
                      </td>
                      <td className="px-5 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(s.last_login_at)}</td>
                      <td className="px-5 py-3">
                        <StatusBadge status={s.is_active ? 'ACTIVE' : 'CANCELLED'} label={s.is_active ? 'Active' : 'Disabled'} />
                      </td>
                      <td className="px-5 py-3 text-right">
                        {s.role === 'STAFF' ? (
                          <div className="flex justify-end gap-1.5">
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => {
                                setPermTarget(s)
                                setEditPerms(s.permissions || [])
                              }}
                            >
                              <ShieldCheck className="h-3.5 w-3.5" /> Permissions
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              title="Force Logout (revoke all sessions)"
                              loading={forceLogoutMut.isPending}
                              onClick={() => {
                                if (window.confirm(`Force-logout ${s.full_name} from all active devices?`)) {
                                  forceLogoutMut.mutate(s.id)
                                }
                              }}
                            >
                              <LogOut className="h-3.5 w-3.5" /> Force Logout
                            </Button>
                            <Button
                              variant={s.is_active ? 'danger' : 'outline'}
                              size="sm"
                              onClick={() => toggleActiveMut.mutate(s)}
                            >
                              {s.is_active ? 'Deactivate' : 'Enable'}
                            </Button>
                          </div>
                        ) : (
                          <span className="text-xs text-muted">Protected</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-obsidian/60 text-muted text-xs uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-3">Invitee</th>
                  <th className="text-left px-5 py-3">Designation</th>
                  <th className="text-left px-5 py-3">Permissions</th>
                  <th className="text-left px-5 py-3">Expires</th>
                  <th className="text-left px-5 py-3">Status</th>
                  <th className="text-right px-5 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {!invitations?.length ? (
                  <tr>
                    <td colSpan={6} className="px-5 py-8 text-center text-muted text-sm">
                      No invitations sent yet.
                    </td>
                  </tr>
                ) : (
                  invitations.map((inv) => (
                    <tr key={inv.id} className="hover:bg-white/[0.02]">
                      <td className="px-5 py-3">
                        <div className="font-medium text-white flex items-center gap-2">
                          <Mail className="h-4 w-4 text-accent" /> {inv.full_name}
                        </div>
                        <div className="text-xs text-muted">{inv.email}</div>
                      </td>
                      <td className="px-5 py-3 text-xs text-white/90">{inv.designation}</td>
                      <td className="px-5 py-3 text-xs text-muted">{inv.permission_keys.length} granted</td>
                      <td className="px-5 py-3 text-xs text-muted whitespace-nowrap">{formatDateTime(inv.expires_at)}</td>
                      <td className="px-5 py-3"><StatusBadge status={inv.status} /></td>
                      <td className="px-5 py-3 text-right">
                        {inv.status !== 'ACCEPTED' && (
                          <div className="flex justify-end gap-1.5">
                            <Button size="sm" variant="secondary" onClick={() => resendMut.mutate(inv.id)}>
                              <RefreshCw className="h-3.5 w-3.5" /> Resend
                            </Button>
                            {inv.status === 'PENDING' && (
                              <Button size="sm" variant="danger" onClick={() => revokeMut.mutate(inv.id)}>
                                <XCircle className="h-3.5 w-3.5" /> Revoke
                              </Button>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Invite Staff Modal */}
      <Modal
        open={inviteOpen}
        onClose={() => setInviteOpen(false)}
        title="Invite Staff Member"
        subtitle="Generates a unique, single-use, 48-hour invitation link."
        maxWidth="max-w-2xl"
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            inviteMut.mutate()
          }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            <Input label="Email Address (Gmail or work email)" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            <Input label="Mobile Number (optional)" value={phone} onChange={(e) => setPhone(e.target.value)} />
            <Input label="Staff Designation" value={designation} onChange={(e) => setDesignation(e.target.value)} required />
          </div>

          <div>
            <p className="text-xs font-semibold text-white mb-2">
              Assign Permissions ({selectedPerms.length} selected)
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-64 overflow-y-auto pr-1">
              {permissions?.map((p) => (
                <label
                  key={p.key}
                  className={`flex items-start gap-2.5 p-2.5 rounded-xl border text-xs cursor-pointer transition-colors ${
                    selectedPerms.includes(p.key)
                      ? 'bg-accent/10 border-accent/40 text-white'
                      : 'bg-obsidian border-line text-muted hover:text-white'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={selectedPerms.includes(p.key)}
                    onChange={() => toggleKey(selectedPerms, setSelectedPerms, p.key)}
                    className="mt-0.5 accent-accent"
                  />
                  <div>
                    <div className="font-semibold text-white">{p.label}</div>
                    <div className="text-[11px] text-muted">{p.description}</div>
                  </div>
                </label>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" type="button" onClick={() => setInviteOpen(false)}>Cancel</Button>
            <Button type="submit" loading={inviteMut.isPending}>Send Invitation</Button>
          </div>
        </form>
      </Modal>

      {/* Edit Staff Permissions Modal */}
      <Modal
        open={!!permTarget}
        onClose={() => setPermTarget(null)}
        title={`Edit Permissions — ${permTarget?.full_name || ''}`}
        subtitle="Changes apply immediately on the backend without redeployment."
        maxWidth="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-80 overflow-y-auto pr-1">
            {permissions?.map((p) => (
              <label
                key={p.key}
                className={`flex items-start gap-2.5 p-2.5 rounded-xl border text-xs cursor-pointer transition-colors ${
                  editPerms.includes(p.key)
                    ? 'bg-accent/10 border-accent/40 text-white'
                    : 'bg-obsidian border-line text-muted hover:text-white'
                }`}
              >
                <input
                  type="checkbox"
                  checked={editPerms.includes(p.key)}
                  onChange={() => toggleKey(editPerms, setEditPerms, p.key)}
                  className="mt-0.5 accent-accent"
                />
                <div>
                  <div className="font-semibold text-white">{p.label}</div>
                  <div className="text-[11px] text-muted">{p.description}</div>
                </div>
              </label>
            ))}
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setPermTarget(null)}>Cancel</Button>
            <Button loading={updatePermsMut.isPending} onClick={() => updatePermsMut.mutate()}>
              Save Permissions ({editPerms.length})
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
