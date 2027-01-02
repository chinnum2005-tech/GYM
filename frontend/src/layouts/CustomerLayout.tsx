import React, { useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Bell,
  CreditCard,
  LayoutDashboard,
  LogOut,
  Menu,
  QrCode,
  RefreshCw,
  ShieldCheck,
  User,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { usePublicSettings } from '../lib/hooks'
import { Logo } from '../components/brand/Logo'
import { Button, IconButton } from '../components/ui'
import { ThemeSwitcher } from '../components/ui/ThemeSwitcher'

export const CustomerLayout: React.FC = () => {
  const { user, isAuthenticated, isCustomer, hasActiveMembership, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const location = useLocation()
  const [open, setOpen] = useState(false)

  const handleLogout = async () => {
    await logout()
    navigate('/')
  }

  return (
    <div className="min-h-screen flex flex-col text-fg">
      <header className="sticky top-0 z-40 border-b border-line/80 bg-surface/75 backdrop-blur-xl transition-colors duration-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="shrink-0">
            <Logo name={gym?.gym_name || 'MD Fitness'} size="sm" />
          </Link>

          <nav className="hidden md:flex items-center gap-1 rounded-2xl bg-surface-2/60 border border-line/70 p-1 text-sm font-medium text-muted">
            <a href="/#about" className="px-3.5 py-1.5 rounded-xl hover:text-fg hover:bg-surface/80 transition-all">
              About
            </a>
            <NavLink
              to="/plans"
              className={({ isActive }) =>
                `px-3.5 py-1.5 rounded-xl transition-all ${
                  isActive ? 'bg-surface text-accent shadow-soft font-semibold' : 'hover:text-fg hover:bg-surface/80'
                }`
              }
            >
              Plans
            </NavLink>
            <a href="/#facilities" className="px-3.5 py-1.5 rounded-xl hover:text-fg hover:bg-surface/80 transition-all">
              Facilities
            </a>
            <a href="/#location" className="px-3.5 py-1.5 rounded-xl hover:text-fg hover:bg-surface/80 transition-all">
              Location
            </a>
            {isCustomer && (
              <NavLink
                to={hasActiveMembership ? '/dashboard' : '/application-status'}
                className={({ isActive }) =>
                  `px-3.5 py-1.5 rounded-xl transition-all ${
                    isActive ? 'bg-surface text-accent shadow-soft font-semibold' : 'hover:text-fg hover:bg-surface/80'
                  }`
                }
              >
                {hasActiveMembership ? 'Dashboard' : 'Payment Status'}
              </NavLink>
            )}
          </nav>

          <div className="hidden md:flex items-center gap-2.5">
            <ThemeSwitcher />
            {isAuthenticated && isCustomer ? (
              <>
                <Link to="/notifications" aria-label="Notifications">
                  <IconButton label="Notifications">
                    <Bell className="h-4 w-4" />
                  </IconButton>
                </Link>
                <Link to={hasActiveMembership ? '/dashboard' : '/application-status'}>
                  <Button variant="secondary" size="sm">
                    <User className="h-3.5 w-3.5" />
                    {user?.full_name.split(' ')[0]}
                  </Button>
                </Link>
                <IconButton label="Log out" onClick={handleLogout}>
                  <LogOut className="h-4 w-4" />
                </IconButton>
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

          <div className="flex md:hidden items-center gap-2">
            <ThemeSwitcher compact />
            <IconButton label={open ? 'Close menu' : 'Open menu'} onClick={() => setOpen((v) => !v)}>
              {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </IconButton>
          </div>
        </div>

        {open && (
          <div className="md:hidden border-t border-line bg-surface/95 backdrop-blur-xl px-4 py-4 space-y-1.5 animate-fade-in">
            <a href="/#about" onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-muted hover:text-fg hover:bg-surface-2/80">About</a>
            <Link to="/plans" onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-muted hover:text-fg hover:bg-surface-2/80">Plans</Link>
            <a href="/#facilities" onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-muted hover:text-fg hover:bg-surface-2/80">Facilities</a>
            <a href="/#location" onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-muted hover:text-fg hover:bg-surface-2/80">Location</a>
            {isCustomer ? (
              <>
                <Link to={hasActiveMembership ? '/dashboard' : '/application-status'} onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-accent font-semibold bg-accent/10">
                  {hasActiveMembership ? 'Member Dashboard' : 'Payment Status'}
                </Link>
                <Link to="/profile" onClick={() => setOpen(false)} className="block px-3 py-2 rounded-xl text-sm text-muted hover:text-fg hover:bg-surface-2/80">Profile</Link>
                <div className="pt-2">
                  <Button variant="danger" size="sm" className="w-full" onClick={() => { setOpen(false); handleLogout() }}>
                    <LogOut className="h-3.5 w-3.5" /> Log Out
                  </Button>
                </div>
              </>
            ) : (
              <div className="pt-2 flex gap-2">
                <Link to="/login" onClick={() => setOpen(false)} className="flex-1">
                  <Button variant="secondary" className="w-full" size="sm">Log In</Button>
                </Link>
                <Link to="/register" onClick={() => setOpen(false)} className="flex-1">
                  <Button variant="primary" className="w-full" size="sm">Join Now</Button>
                </Link>
              </div>
            )}
          </div>
        )}
      </header>

      <main key={location.pathname} className="flex-1 animate-page">
        <Outlet />
      </main>

      <footer className="theme-footer border-t border-line py-14 transition-colors duration-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 md:grid-cols-3 gap-10">
          <div className="space-y-3">
            <Logo name={gym?.gym_name || 'MD Fitness'} subtitle={gym?.city || ''} size="sm" />
            <p className="text-sm text-muted max-w-xs leading-relaxed">
              {gym?.tagline || 'Train Hard. Live Strong.'}
            </p>
          </div>
          <div className="space-y-2 text-sm text-muted">
            <p className="text-fg font-display font-bold mb-2.5">Contact</p>
            <p>{gym?.address}{gym?.city ? `, ${gym.city}` : ''}</p>
            <p>{gym?.phone}</p>
            <p>{gym?.email}</p>
          </div>
          <div className="space-y-2 text-sm text-muted">
            <p className="text-fg font-display font-bold mb-2.5">Quick Links</p>
            <div className="flex flex-col gap-2">
              <Link to="/plans" className="hover:text-accent transition-colors w-fit">Membership Plans</Link>
              <Link to="/login" className="hover:text-accent transition-colors w-fit">Member Login</Link>
              <Link to="/register" className="hover:text-accent transition-colors w-fit">New Registration</Link>
              <Link to="/admin/login" className="hover:text-accent transition-colors w-fit">Staff / Admin Portal</Link>
            </div>
          </div>
        </div>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 mt-10 pt-6 border-t border-line/70 flex flex-col sm:flex-row justify-between gap-2 text-xs text-muted">
          <span>© {new Date().getFullYear()} {gym?.gym_name || 'MD Fitness'}. All rights reserved.</span>
          <span>Secure owner-verified membership platform</span>
        </div>
      </footer>
    </div>
  )
}

export const CustomerDashLayout: React.FC = () => {
  const { user, hasActiveMembership, logout } = useAuth()
  const { data: gym } = usePublicSettings()
  const navigate = useNavigate()
  const location = useLocation()
  const [mobileOpen, setMobileOpen] = useState(false)

  const navItems = hasActiveMembership
    ? [
        { to: '/dashboard', label: 'Member Dashboard', icon: LayoutDashboard },
        { to: '/membership-card', label: 'Member Card', icon: QrCode },
        { to: '/application-status', label: 'Payment Status', icon: RefreshCw },
        { to: '/renew', label: 'Renew / Plans', icon: RefreshCw },
        { to: '/payments', label: 'Payments', icon: CreditCard },
        { to: '/notifications', label: 'Notifications', icon: Bell },
        { to: '/profile', label: 'Profile', icon: User },
        { to: '/security', label: 'Security', icon: ShieldCheck },
      ]
    : [
        { to: '/application-status', label: 'Payment Status', icon: QrCode },
        { to: '/renew', label: 'Membership Plans', icon: RefreshCw },
        { to: '/payments', label: 'Payment History', icon: CreditCard },
        { to: '/notifications', label: 'Notifications', icon: Bell },
        { to: '/profile', label: 'Profile', icon: User },
        { to: '/security', label: 'Security', icon: ShieldCheck },
      ]

  return (
    <div className="min-h-screen text-fg flex flex-col lg:flex-row">
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-64 bg-surface/90 backdrop-blur-xl border-r border-line flex flex-col transition-transform duration-200 shadow-card lg:shadow-none ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-16 px-5 flex items-center justify-between border-b border-line shrink-0">
          <Link to="/" onClick={() => setMobileOpen(false)}>
            <Logo name={gym?.gym_name || 'MD Fitness'} subtitle="Member Portal" size="sm" />
          </Link>
          <IconButton label="Close sidebar" className="lg:hidden" size="sm" onClick={() => setMobileOpen(false)}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                  isActive
                    ? 'btn-soft-themed font-semibold'
                    : 'text-muted hover:text-fg hover:bg-surface-2/80 border border-transparent'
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
            <p className="text-sm font-semibold text-fg truncate">{user?.full_name}</p>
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
        <div className="fixed inset-0 bg-black/50 backdrop-blur-xs z-30 lg:hidden animate-fade-in" onClick={() => setMobileOpen(false)} />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b border-line bg-surface/75 backdrop-blur-xl px-4 sm:px-8 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <IconButton label="Open sidebar" className="lg:hidden" onClick={() => setMobileOpen(true)}>
              <Menu className="h-5 w-5" />
            </IconButton>
            <span className="text-sm text-muted hidden sm:inline">Welcome back,</span>
            <span className="text-sm font-bold text-fg truncate max-w-[160px] sm:max-w-none">{user?.full_name}</span>
          </div>
          <div className="flex items-center gap-2.5">
            <ThemeSwitcher />
            <Link to="/plans">
              <Button variant="soft" size="sm">Explore Plans</Button>
            </Link>
          </div>
        </header>
        <main key={location.pathname} className="flex-1 p-4 sm:p-6 lg:p-8 max-w-6xl w-full mx-auto animate-page">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
