import React, { useEffect } from 'react'
import { Loader2, X } from 'lucide-react'
import { statusColorClasses, humanizeEnum } from '../../lib/format'

export type ButtonVariant = 'primary' | 'secondary' | 'outline' | 'soft' | 'danger' | 'ghost'
export type ButtonSize = 'sm' | 'md' | 'lg'

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: ButtonVariant
    size?: ButtonSize
    loading?: boolean
  }
> = ({ variant = 'primary', size = 'md', loading, className = '', children, disabled, ...props }) => {
  const base =
    'inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 font-semibold rounded-xl transition-all duration-200 ease-out disabled:opacity-50 disabled:cursor-not-allowed disabled:transform-none focus:outline-none focus:ring-2 focus:ring-accent/45 focus:ring-offset-1 focus:ring-offset-obsidian select-none'
  const variants: Record<ButtonVariant, string> = {
    primary: 'btn-primary-themed border border-transparent',
    secondary:
      'bg-surface-2 text-fg border border-line hover:border-accent/45 hover:bg-surface hover:-translate-y-0.5 active:scale-[0.985] shadow-soft',
    outline:
      'border border-line text-fg bg-transparent hover:border-accent/60 hover:text-accent hover:bg-accent/5 hover:-translate-y-0.5 active:scale-[0.985]',
    soft: 'btn-soft-themed',
    danger:
      'bg-red-500/12 text-red-400 border border-red-500/30 hover:bg-red-500/20 hover:border-red-500/45 hover:-translate-y-0.5 active:scale-[0.985]',
    ghost: 'text-muted hover:text-fg hover:bg-surface-2/80 active:scale-[0.985]',
  }
  const sizes: Record<ButtonSize, string> = {
    sm: 'h-8 text-xs px-3',
    md: 'h-10 text-sm px-4',
    lg: 'h-12 text-sm px-6 tracking-wide',
  }
  return (
    <button
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
      disabled={disabled || loading}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin shrink-0" />}
      {children}
    </button>
  )
}

export const IconButton: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    label: string
    variant?: 'ghost' | 'soft' | 'secondary' | 'danger'
    shape?: 'rounded' | 'circle'
    size?: 'sm' | 'md'
  }
> = ({
  label,
  variant = 'ghost',
  shape = 'rounded',
  size = 'md',
  className = '',
  children,
  ...props
}) => {
  const variants = {
    ghost: 'text-muted hover:text-fg hover:bg-surface-2/90',
    soft: 'btn-soft-themed',
    secondary: 'bg-surface-2 text-fg border border-line hover:border-accent/50 shadow-soft',
    danger: 'text-red-400 bg-red-500/10 border border-red-500/25 hover:bg-red-500/20',
  }
  const sizes = {
    sm: 'h-8 w-8',
    md: 'h-9 w-9',
  }
  return (
    <button
      type={props.type || 'button'}
      aria-label={label}
      title={props.title || label}
      className={`inline-flex items-center justify-center shrink-0 transition-all duration-200 hover:-translate-y-0.5 active:scale-95 disabled:opacity-45 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/45 ${
        shape === 'circle' ? 'rounded-full' : 'rounded-xl'
      } ${sizes[size]} ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

export const Input: React.FC<
  React.InputHTMLAttributes<HTMLInputElement> & { label?: string; error?: string; hint?: string }
> = ({ label, error, hint, className = '', ...props }) => (
  <div className="w-full">
    {label && <label className="block text-xs font-semibold text-muted mb-1.5">{label}</label>}
    <input
      className={`w-full rounded-xl bg-surface-2/65 border border-line px-3.5 py-2.5 text-sm text-fg placeholder:text-muted/60 focus:outline-none focus:bg-surface focus:border-accent/70 focus:ring-2 focus:ring-accent/20 transition-all duration-200 ${
        error ? 'border-red-500/60 focus:border-red-500' : ''
      } ${className}`}
      {...props}
    />
    {error && <p className="text-xs text-red-400 mt-1">{error}</p>}
    {!error && hint && <p className="text-[11px] text-muted mt-1">{hint}</p>}
  </div>
)

export const Select: React.FC<
  React.SelectHTMLAttributes<HTMLSelectElement> & { label?: string }
> = ({ label, className = '', children, ...props }) => (
  <div className="w-full">
    {label && <label className="block text-xs font-semibold text-muted mb-1.5">{label}</label>}
    <select
      className={`w-full rounded-xl bg-surface-2/65 border border-line px-3.5 py-2.5 text-sm text-fg focus:outline-none focus:bg-surface focus:border-accent/70 focus:ring-2 focus:ring-accent/20 transition-all duration-200 ${className}`}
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
    {label && <label className="block text-xs font-semibold text-muted mb-1.5">{label}</label>}
    <textarea
      className={`w-full rounded-xl bg-surface-2/65 border border-line px-3.5 py-2.5 text-sm text-fg placeholder:text-muted/60 focus:outline-none focus:bg-surface focus:border-accent/70 focus:ring-2 focus:ring-accent/20 transition-all duration-200 ${className}`}
      {...props}
    />
  </div>
)

export const Card: React.FC<{
  className?: string
  hoverable?: boolean
  children: React.ReactNode
}> = ({ className = '', hoverable = false, children }) => (
  <div
    className={`rounded-2xl surface-card border border-line ${
      hoverable ? 'surface-card-hover' : ''
    } ${className}`}
  >
    {children}
  </div>
)

export const StatusBadge: React.FC<{ status: string; label?: string }> = ({ status, label }) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold tracking-wide border whitespace-nowrap ${statusColorClasses(
      status
    )}`}
  >
    <span className="h-1.5 w-1.5 rounded-full bg-current opacity-85" />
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
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-sm animate-fade-in"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        onClick={(e) => e.stopPropagation()}
        className={`w-full ${maxWidth} max-h-[90vh] overflow-y-auto rounded-3xl surface-card border border-line animate-scale-in`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4 sticky top-0 bg-surface/90 backdrop-blur-md z-10">
          <div>
            <h3 className="text-lg font-display font-bold text-fg">{title}</h3>
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          <IconButton label="Close dialog" onClick={onClose} size="sm">
            <X className="h-4 w-4" />
          </IconButton>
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
  <div className="flex flex-col items-center justify-center text-center py-14 px-6 animate-fade-up">
    {icon && (
      <div className="h-14 w-14 rounded-2xl btn-soft-themed flex items-center justify-center mb-4">
        {icon}
      </div>
    )}
    <h4 className="text-base font-display font-bold text-fg">{title}</h4>
    <p className="text-sm text-muted max-w-md mt-1.5 leading-relaxed">{description}</p>
    {action && <div className="mt-6">{action}</div>}
  </div>
)

export const SkeletonCard: React.FC<{ className?: string }> = ({ className = 'h-28' }) => (
  <div className={`rounded-2xl border border-line skeleton-shimmer ${className}`} />
)

export const LoadingScreen: React.FC<{ label?: string }> = ({ label = 'Loading...' }) => (
  <div className="w-full space-y-4 py-6 animate-fade-in">
    <div className="flex items-center gap-2.5 text-sm text-muted px-1">
      <Loader2 className="h-4 w-4 animate-spin text-accent" />
      <span>{label}</span>
    </div>
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <SkeletonCard className="h-24" />
      <SkeletonCard className="h-24" />
      <SkeletonCard className="h-24" />
      <SkeletonCard className="h-24" />
    </div>
    <SkeletonCard className="h-48" />
  </div>
)
