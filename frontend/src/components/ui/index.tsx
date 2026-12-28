import React from 'react'
import { Loader2, X } from 'lucide-react'
import { statusColorClasses, humanizeEnum } from '../../lib/format'

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost'
    size?: 'sm' | 'md' | 'lg'
    loading?: boolean
  }
> = ({ variant = 'primary', size = 'md', loading, className = '', children, disabled, ...props }) => {
  const base =
    'inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 font-semibold rounded-xl transition-all duration-150 disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/40'
  const variants = {
    primary: 'bg-accent text-obsidian hover:bg-accent-hover shadow-glow',
    secondary: 'bg-surface-2 text-white hover:bg-[#2C303A] border border-line',
    outline: 'border border-line text-white hover:border-accent/60 hover:text-accent bg-transparent',
    danger: 'bg-red-500/15 text-red-400 border border-red-500/30 hover:bg-red-500/25',
    ghost: 'text-muted hover:text-white hover:bg-white/5',
  }
  const sizes = {
    sm: 'text-xs px-3 py-1.5',
    md: 'text-sm px-4 py-2.5',
    lg: 'text-sm px-6 py-3.5',
  }
  return (
    <button
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
      disabled={disabled || loading}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  )
}

export const Input: React.FC<
  React.InputHTMLAttributes<HTMLInputElement> & { label?: string; error?: string }
> = ({ label, error, className = '', ...props }) => (
  <div className="w-full">
    {label && <label className="block text-xs font-medium text-muted mb-1.5">{label}</label>}
    <input
      className={`w-full rounded-xl bg-obsidian border border-line px-3.5 py-2.5 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70 focus:ring-1 focus:ring-accent/40 transition-colors ${
        error ? 'border-red-500/60' : ''
      } ${className}`}
      {...props}
    />
    {error && <p className="text-xs text-red-400 mt-1">{error}</p>}
  </div>
)

export const Select: React.FC<
  React.SelectHTMLAttributes<HTMLSelectElement> & { label?: string }
> = ({ label, className = '', children, ...props }) => (
  <div className="w-full">
    {label && <label className="block text-xs font-medium text-muted mb-1.5">{label}</label>}
    <select
      className={`w-full rounded-xl bg-obsidian border border-line px-3.5 py-2.5 text-sm text-white focus:outline-none focus:border-accent/70 focus:ring-1 focus:ring-accent/40 transition-colors ${className}`}
      {...props}
    >
      {children}
    </select>
  </div>
)

export const Textarea: React.FC<
  React.TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }
> = ({ label, className = '', ...props }) => (
  <div className="w-full">
    {label && <label className="block text-xs font-medium text-muted mb-1.5">{label}</label>}
    <textarea
      className={`w-full rounded-xl bg-obsidian border border-line px-3.5 py-2.5 text-sm text-white placeholder:text-muted/60 focus:outline-none focus:border-accent/70 focus:ring-1 focus:ring-accent/40 transition-colors ${className}`}
      {...props}
    />
  </div>
)

export const Card: React.FC<{ className?: string; children: React.ReactNode }> = ({
  className = '',
  children,
}) => (
  <div className={`rounded-2xl bg-surface border border-line ${className}`}>{children}</div>
)

export const StatusBadge: React.FC<{ status: string; label?: string }> = ({ status, label }) => (
  <span
    className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold tracking-wide border whitespace-nowrap ${statusColorClasses(
      status
    )}`}
  >
    {label || humanizeEnum(status)}
  </span>
)

export const Modal: React.FC<{
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  maxWidth?: string
  children: React.ReactNode
}> = ({ open, onClose, title, subtitle, maxWidth = 'max-w-lg', children }) => {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div
        className={`w-full ${maxWidth} max-h-[90vh] overflow-y-auto rounded-2xl bg-surface border border-line shadow-2xl`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4 sticky top-0 bg-surface z-10">
          <div>
            <h3 className="text-lg font-display font-semibold text-white">{title}</h3>
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-muted hover:text-white hover:bg-white/5 transition-colors"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="p-6">{children}</div>
      </div>
    </div>
  )
}

export const EmptyState: React.FC<{
  icon?: React.ReactNode
  title: string
  description: string
  action?: React.ReactNode
}> = ({ icon, title, description, action }) => (
  <div className="flex flex-col items-center justify-center text-center py-14 px-6">
    {icon && (
      <div className="h-12 w-12 rounded-2xl bg-surface-2 border border-line flex items-center justify-center text-accent mb-4">
        {icon}
      </div>
    )}
    <h4 className="text-base font-display font-semibold text-white">{title}</h4>
    <p className="text-sm text-muted max-w-md mt-1.5">{description}</p>
    {action && <div className="mt-5">{action}</div>}
  </div>
)

export const LoadingScreen: React.FC<{ label?: string }> = ({ label = 'Loading...' }) => (
  <div className="min-h-[280px] flex flex-col items-center justify-center gap-3 text-muted">
    <Loader2 className="h-6 w-6 animate-spin text-accent" />
    <span className="text-sm">{label}</span>
  </div>
)

export const SkeletonCard: React.FC<{ className?: string }> = ({ className = 'h-28' }) => (
  <div className={`rounded-2xl bg-surface border border-line animate-pulse ${className}`} />
)
