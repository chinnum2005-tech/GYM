import React, { useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Bell,
  CreditCard,
  LayoutDashboard,
  LogOut,
  Menu,
  QrCode,
  RefreshCw,
  User,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { usePublicSettings } from '../lib/hooks'
import { Logo } from '../components/brand/Logo'
import { Button } from '../components/ui'

export const CustomerLayout: React.FC = () => {
  const { user, isAuthenticated, isCustomer, hasActiveMembership, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)

  const handleLogout = async () => {
    await logout()
    navigate('/')
  }

  return (
    <div className="min-h-screen flex flex-col bg-obsidian text-white">
      <header className="sticky top-0 z-40 border-b border-line/80 bg-obsidian/90 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="shrink-0">
            <Logo name={gym?.gym_name || 'Apex Iron Gym'} size="sm" />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-muted">
            <a href="/#about" className="hover:text-white transition-colors">About</a>
            <NavLink to="/plans" className={({ isActive }) => isActive ? 'text-accent' : 'hover:text-white transition-colors'}>Plans</NavLink>
            <a href="/#facilities" className="hover:text-white transition-colors">Facilities</a>
            <a href="/#location" className="hover:text-white transition-colors">Location</a>
            {isCustomer && (
              <NavLink
                to={hasActiveMembership ? '/dashboard' : '/application-status'}
                className={({ isActive }) => isActive ? 'text-accent' : 'hover:text-white transition-colors'}
              >
                {hasActiveMembership ? 'Member Dashboard' : 'Application Status'}
              </NavLink>
            )}
          </nav>

          <div className="hidden md:flex items-center gap-3">
            {isAuthenticated && isCustomer ? (
              <>
                <Link
                  to="/notifications"
                  className="p-2 rounded-xl text-muted hover:text-white hover:bg-surface transition-colors"
                  title="Notifications"
                >
                  <Bell className="h-4 w-4" />
                </Link>
                <Link to={hasActiveMembership ? '/dashboard' : '/application-status'}>
                  <Button variant="secondary" size="sm">
                    <User className="h-3.5 w-3.5" />
                    {user?.full_name.split(' ')[0]}
                  </Button>
                </Link>
                <Button variant="ghost" size="sm" onClick={handleLogout}>
                  <LogOut className="h-4 w-4" />
                </Button>
              </>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm">Log In</Button>
                </Link>
                <Link to="/register">
                  <Button variant="primary" size="sm">Join Now</Button>
                </Link>
              </>
            )}
          </div>

          <button
            className="md:hidden p-2 rounded-xl text-muted hover:text-white hover:bg-surface"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {open && (
          <div className="md:hidden border-t border-line bg-surface px-4 py-4 space-y-2">
            <a href="/#about" onClick={() => setOpen(false)} className="block py-2 text-sm text-muted hover:text-white">About</a>
            <Link to="/plans" onClick={() => setOpen(false)} className="block py-2 text-sm text-muted hover:text-white">Plans</Link>
            <a href="/#facilities" onClick={() => setOpen(false)} className="block py-2 text-sm text-muted hover:text-white">Facilities</a>
            <a href="/#location" onClick={() => setOpen(false)} className="block py-2 text-sm text-muted hover:text-white">Location</a>
            {isCustomer ? (
              <>
                <Link to="/dashboard" onClick={() => setOpen(false)} className="block py-2 text-sm text-accent font-medium">Dashboard</Link>
                <Link to="/profile" onClick={() => setOpen(false)} className="block py-2 text-sm text-muted hover:text-white">Profile</Link>
                <button onClick={() => { setOpen(false); handleLogout() }} className="block py-2 text-sm text-red-400">Log Out</button>
              </>
            ) : (
              <div className="pt-2 flex gap-2">
                <Link to="/login" onClick={() => setOpen(false)} className="flex-1"><Button variant="secondary" className="w-full" size="sm">Log In</Button></Link>
                <Link to="/register" onClick={() => setOpen(false)} className="flex-1"><Button variant="primary" className="w-full" size="sm">Join Now</Button></Link>
              </div>
            )}
          </div>
        )}
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-line bg-[#0C0D10] py-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 md:grid-cols-3 gap-8">
          <div>
            <Logo name={gym?.gym_name || 'Apex Iron Gym'} subtitle={gym?.city || ''} size="sm" />
            <p className="text-sm text-muted mt-3 max-w-xs leading-relaxed">
              {gym?.tagline || 'Forge Strength. Own Every Rep.'}
            </p>
          </div>
          <div className="space-y-2 text-sm text-muted">
            <p className="text-white font-semibold mb-2">Contact</p>
            <p>{gym?.address}, {gym?.city}</p>
            <p>{gym?.phone}</p>
            <p>{gym?.email}</p>
          </div>
          <div className="space-y-2 text-sm text-muted">
            <p className="text-white font-semibold mb-2">Quick Links</p>
            <div className="flex flex-col gap-1.5">
              <Link to="/plans" className="hover:text-accent transition-colors">Membership Plans</Link>
              <Link to="/login" className="hover:text-accent transition-colors">Member Login</Link>
              <Link to="/register" className="hover:text-accent transition-colors">New Registration</Link>
              <Link to="/admin/login" className="hover:text-accent transition-colors">Staff / Admin Portal</Link>
            </div>
          </div>
        </div>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 mt-10 pt-6 border-t border-line/60 flex flex-col sm:flex-row justify-between gap-2 text-xs text-muted">
          <span>© {new Date().getFullYear()} {gym?.gym_name || 'Apex Iron Gym'}. All rights reserved.</span>
          <span>Secured membership & payment platform</span>
        </div>
      </footer>
    </div>
  )
}

export const CustomerDashLayout: React.FC = () => {
  const { user, hasActiveMembership, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const [mobileOpen, setMobileOpen] = useState(false)

  const navItems = hasActiveMembership
    ? [
        { to: '/dashboard', label: 'Member Dashboard', icon: LayoutDashboard },
        { to: '/membership-card', label: 'Member Card', icon: QrCode },
        { to: '/application-status', label: 'Application Status', icon: RefreshCw },
        { to: '/renew', label: 'Renew / Plans', icon: RefreshCw },
        { to: '/payments', label: 'Payments', icon: CreditCard },
        { to: '/notifications', label: 'Notifications', icon: Bell },
        { to: '/profile', label: 'Profile', icon: User },
      ]
    : [
        { to: '/application-status', label: 'Application Status', icon: LayoutDashboard },
        { to: '/renew', label: 'Membership Plans', icon: RefreshCw },
        { to: '/payments', label: 'Payment History', icon: CreditCard },
        { to: '/profile', label: 'Profile', icon: User },
      ]

  return (
    <div className="min-h-screen bg-obsidian text-white flex flex-col lg:flex-row">
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-64 bg-surface border-r border-line flex flex-col transition-transform duration-200 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-16 px-5 flex items-center justify-between border-b border-line">
          <Link to="/" onClick={() => setMobileOpen(false)}>
            <Logo name={gym?.gym_name || 'Apex Iron'} subtitle="Member Portal" size="sm" />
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

        <div className="p-4 border-t border-line space-y-3">
          <div className="px-2">
            <p className="text-sm font-semibold text-white truncate">{user?.full_name}</p>
            <p className="text-xs text-muted truncate">{user?.email}</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            className="w-full"
            onClick={async () => {
              await logout()
              navigate('/')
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
        <header className="h-16 border-b border-line bg-obsidian/80 backdrop-blur-md px-4 sm:px-8 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-2 rounded-xl text-muted hover:text-white hover:bg-surface"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-sm text-muted hidden sm:inline">Welcome back,</span>
            <span className="text-sm font-semibold text-white">{user?.full_name}</span>
          </div>
          <div className="flex items-center gap-2">
            <Link to="/plans">
              <Button variant="outline" size="sm">Explore Plans</Button>
            </Link>
          </div>
        </header>
        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
