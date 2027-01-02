import React, { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  BadgePercent,
  BarChart3,
  Bell,
  ClipboardCheck,
  ClipboardList,
  CreditCard,
  Dumbbell,
  ExternalLink,
  IdCard,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldAlert,
  UserCog,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import { usePublicSettings } from '../lib/hooks'
import { Logo } from '../components/brand/Logo'
import { Button, IconButton } from '../components/ui'
import { ThemeSwitcher } from '../components/ui/ThemeSwitcher'
import type { NotificationItem } from '../types'

interface NavItem {
  to: string
  label: string
  icon: React.ComponentType<{ className?: string }>
  permission: string
  end?: boolean
  badge?: number
}

export const AdminLayout: React.FC = () => {
  const { user, isOwner, hasPermission, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const location = useLocation()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const notifRef = useRef<HTMLDivElement>(null)
  const qc = useQueryClient()

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) setNotifOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [])

  const { data: adminNotifs = [] } = useQuery({
    queryKey: ['admin-notifications'],
    refetchInterval: 15_000,
    queryFn: async () => (await api.get<NotificationItem[]>('/notifications')).data,
  })
  const unreadNotifs = adminNotifs.filter((n) => !n.is_read).length

  const markAllReadMut = useMutation({
    mutationFn: async () => api.post('/notifications/read-all'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-notifications'] }),
  })
  const markOneReadMut = useMutation({
    mutationFn: async (id: string) => api.post(`/notifications/${id}/read`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-notifications'] }),
  })

  const canViewDash = hasPermission('view_dashboard')
  const { data: dash } = useQuery({
    queryKey: ['admin-dashboard'],
    enabled: canViewDash,
    queryFn: async () =>
      (
        await api.get<{
          summary: {
            new_membership_requests?: number
            payments_awaiting_confirmation?: number
          }
        }>('/admin/dashboard')
      ).data,
  })

  const pendingReqCount = dash?.summary?.new_membership_requests || 0
  const awaitingConfirmCount = dash?.summary?.payments_awaiting_confirmation || 0

  const allNavItems: NavItem[] = [
    { to: '/admin', label: 'Dashboard', icon: LayoutDashboard, permission: 'view_dashboard', end: true },
    {
      to: '/admin/membership-requests',
      label: 'UPI Requests',
      icon: ClipboardCheck,
      permission: 'view_membership_requests',
      badge: pendingReqCount + awaitingConfirmCount,
    },
    { to: '/admin/customers', label: 'Customers', icon: Users, permission: 'view_customers' },
    { to: '/admin/registrations', label: 'Registrations', icon: ClipboardList, permission: 'view_membership_requests' },
    { to: '/admin/memberships', label: 'Memberships', icon: IdCard, permission: 'manage_memberships' },
    { to: '/admin/payments', label: 'Payments', icon: CreditCard, permission: 'view_payments', badge: awaitingConfirmCount },
    { to: '/admin/plans', label: 'Plans & Pricing', icon: Dumbbell, permission: 'view_membership_plans' },
    { to: '/admin/coupons', label: 'Discounts', icon: BadgePercent, permission: 'manage_discounts' },
    { to: '/admin/reports', label: 'Reports', icon: BarChart3, permission: 'view_reports' },
    { to: '/admin/notifications', label: 'Announcements', icon: Bell, permission: 'send_notifications' },
    { to: '/admin/staff', label: 'Staff & Roles', icon: UserCog, permission: 'manage_staff' },
    { to: '/admin/audit-logs', label: 'Audit Logs', icon: ShieldAlert, permission: 'view_audit_logs' },
    { to: '/admin/settings', label: 'Gym Settings', icon: Settings, permission: 'manage_gym_settings' },
  ]

  const navItems = allNavItems.filter((item) => {
    if (item.to === '/admin/staff') return isOwner
    return hasPermission(item.permission)
  })

  return (
    <div className="min-h-screen text-fg flex">
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-64 bg-surface/90 backdrop-blur-xl border-r border-line flex flex-col transition-transform duration-200 shadow-card lg:shadow-none ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-16 px-5 flex items-center justify-between border-b border-line shrink-0">
          <Link to="/admin" onClick={() => setMobileOpen(false)}>
            <Logo name={gym?.gym_name || 'MD Fitness'} subtitle={isOwner ? 'Owner Console' : 'Staff Console'} size="sm" />
          </Link>
          <IconButton label="Close sidebar" className="lg:hidden" size="sm" onClick={() => setMobileOpen(false)}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.length === 0 ? (
            <p className="text-xs text-muted px-3 py-4 leading-relaxed">
              No modules assigned yet. Ask the gym owner to grant permissions.
            </p>
          ) : (
            navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                    isActive
                      ? 'btn-soft-themed font-semibold'
                      : 'text-muted hover:text-fg hover:bg-surface-2/80 border border-transparent'
                  }`
                }
              >
                <span className="flex items-center gap-3 min-w-0">
                  <item.icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </span>
                {item.badge && item.badge > 0 ? (
                  <span className="px-2 py-0.5 text-[10px] font-bold rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30 tabular-nums">
                    {item.badge}
                  </span>
                ) : null}
              </NavLink>
            ))
          )}
          <div className="pt-2 mt-2 border-t border-line/70">
            <NavLink
              to="/admin/security"
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                  isActive
                    ? 'btn-soft-themed font-semibold'
                    : 'text-muted hover:text-fg hover:bg-surface-2/80 border border-transparent'
                }`
              }
            >
              <Settings className="h-4 w-4 shrink-0" />
              <span className="truncate">Account Security</span>
            </NavLink>
          </div>
        </nav>

        <div className="p-4 border-t border-line space-y-3 shrink-0">
          <div className="px-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-semibold text-fg truncate">{user?.full_name}</p>
              <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full btn-soft-themed">
                {user?.role}
              </span>
            </div>
            <p className="text-xs text-muted truncate mt-0.5">{user?.email}</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            className="w-full"
            onClick={async () => {
              await logout()
              navigate('/admin/login')
            }}
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </Button>
        </div>
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-xs z-30 lg:hidden animate-fade-in" onClick={() => setMobileOpen(false)} />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b border-line bg-surface/75 backdrop-blur-xl px-4 sm:px-8 flex items-center justify-between sticky top-0 z-20 gap-3">
          <div className="flex items-center gap-3">
            <IconButton label="Open sidebar" className="lg:hidden" onClick={() => setMobileOpen(true)}>
              <Menu className="h-5 w-5" />
            </IconButton>
            <span className="inline-flex items-center gap-2 text-xs text-emerald-400 font-semibold px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              Live DB Sync
            </span>
          </div>
          <div className="flex items-center gap-2.5">
            {/* Live Admin Notification Bell */}
            <div ref={notifRef} className="relative">
              <button
                type="button"
                aria-label="Admin notifications"
                onClick={() => setNotifOpen((v) => !v)}
                className="relative h-9 w-9 rounded-xl border border-line bg-surface-2/80 text-fg hover:border-accent/50 inline-flex items-center justify-center transition-all hover:-translate-y-0.5 active:scale-95"
              >
                <Bell className="h-4 w-4 text-accent" />
                {unreadNotifs > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-bold flex items-center justify-center tabular-nums shadow">
                    {unreadNotifs > 9 ? '9+' : unreadNotifs}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl surface-card border border-line z-50 overflow-hidden animate-scale-in">
                  <div className="px-4 py-3 border-b border-line flex items-center justify-between">
                    <div>
                      <p className="text-sm font-display font-bold text-fg">Alerts &amp; Approvals</p>
                      <p className="text-[11px] text-muted">{unreadNotifs} unread</p>
                    </div>
                    {unreadNotifs > 0 && (
                      <Button variant="ghost" size="sm" onClick={() => markAllReadMut.mutate()}>
                        Mark all read
                      </Button>
                    )}
                  </div>
                  <div className="max-h-80 overflow-y-auto divide-y divide-line">
                    {adminNotifs.length === 0 ? (
                      <p className="text-xs text-muted text-center py-8">No notifications yet.</p>
                    ) : (
                      adminNotifs.slice(0, 15).map((n) => (
                        <button
                          key={n.id}
                          type="button"
                          onClick={() => {
                            if (!n.is_read) markOneReadMut.mutate(n.id)
                            setNotifOpen(false)
                            if (n.notification_type === 'PAYMENT' || n.title.toLowerCase().includes('payment')) {
                              navigate('/admin/membership-requests')
                            }
                          }}
                          className={`w-full text-left px-4 py-3 hover:bg-surface-2/70 transition-colors ${
                            n.is_read ? 'opacity-70' : 'bg-accent/5'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <p className="text-xs font-semibold text-fg">{n.title}</p>
                            {!n.is_read && <span className="h-2 w-2 rounded-full bg-accent shrink-0 mt-1" />}
                          </div>
                          <p className="text-xs text-muted mt-0.5 leading-snug">{n.message}</p>
                          <p className="text-[10px] text-muted/80 mt-1">{formatDateTime(n.created_at)}</p>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
            <ThemeSwitcher />
            <Link to="/" target="_blank">
              <Button variant="ghost" size="sm">
                <span className="hidden sm:inline">Member Site</span>
                <ExternalLink className="h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>
        </header>

        <main key={location.pathname} className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto animate-page">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
