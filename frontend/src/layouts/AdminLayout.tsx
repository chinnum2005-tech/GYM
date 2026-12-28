import React, { useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  BadgePercent,
  BarChart3,
  Bell,
  ClipboardList,
  CreditCard,
  Dumbbell,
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
import { usePublicSettings } from '../lib/hooks'
import { Logo } from '../components/brand/Logo'
import { Button } from '../components/ui'

export const AdminLayout: React.FC = () => {
  const { user, isOwner, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const [mobileOpen, setMobileOpen] = useState(false)

  const navItems = [
    { to: '/admin', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/admin/customers', label: 'Customers', icon: Users },
    { to: '/admin/registrations', label: 'Registrations', icon: ClipboardList },
    { to: '/admin/memberships', label: 'Memberships', icon: IdCard },
    { to: '/admin/payments', label: 'Payments', icon: CreditCard },
    { to: '/admin/plans', label: 'Plans & Pricing', icon: Dumbbell },
    { to: '/admin/coupons', label: 'Discounts', icon: BadgePercent },
    { to: '/admin/reports', label: 'Reports', icon: BarChart3 },
    ...(isOwner
      ? [
          { to: '/admin/notifications', label: 'Announcements', icon: Bell },
          { to: '/admin/staff', label: 'Staff & Roles', icon: UserCog },
          { to: '/admin/audit-logs', label: 'Audit Logs', icon: ShieldAlert },
          { to: '/admin/settings', label: 'Gym Settings', icon: Settings },
        ]
      : []),
  ]

  return (
    <div className="min-h-screen bg-obsidian text-white flex">
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-64 bg-surface border-r border-line flex flex-col transition-transform duration-200 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-16 px-5 flex items-center justify-between border-b border-line shrink-0">
          <Link to="/admin" onClick={() => setMobileOpen(false)}>
            <Logo name={gym?.gym_name || 'Apex Iron'} subtitle="Admin Console" size="sm" />
          </Link>
          <button className="lg:hidden text-muted" onClick={() => setMobileOpen(false)}>
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-accent/15 text-accent border border-accent/25'
                    : 'text-muted hover:text-white hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" />
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="p-4 border-t border-line space-y-3 shrink-0">
          <div className="px-2">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-semibold text-white truncate">{user?.full_name}</p>
              <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-accent/15 text-accent border border-accent/30">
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
        <div className="fixed inset-0 bg-black/60 z-30 lg:hidden" onClick={() => setMobileOpen(false)} />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b border-line bg-obsidian/85 backdrop-blur-md px-4 sm:px-8 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-2 rounded-xl text-muted hover:text-white hover:bg-surface"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-400 font-medium">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              Live DB Sync
            </span>
          </div>
          <Link to="/" target="_blank" className="text-xs text-muted hover:text-accent transition-colors">
            View Customer Portal →
          </Link>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
