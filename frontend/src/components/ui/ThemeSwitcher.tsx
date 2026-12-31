import React, { useEffect, useRef, useState } from 'react'
import { Check, Monitor, Moon, Sparkles, Sun } from 'lucide-react'
import { type ThemePreference, useTheme } from '../../context/ThemeContext'

const OPTIONS: Array<{
  id: ThemePreference
  label: string
  description: string
  icon: React.ComponentType<{ className?: string }>
  swatch: string
}> = [
  {
    id: 'system',
    label: 'System',
    description: 'Match device theme',
    icon: Monitor,
    swatch: 'linear-gradient(135deg, #111827 50%, #f6f7fb 50%)',
  },
  {
    id: 'dark',
    label: 'Dark',
    description: 'Premium obsidian',
    icon: Moon,
    swatch: 'linear-gradient(135deg, #0b0c0f 0%, #2c303c 65%, #c6ff3d 100%)',
  },
  {
    id: 'light',
    label: 'Light',
    description: 'Clean porcelain',
    icon: Sun,
    swatch: 'linear-gradient(135deg, #ffffff 0%, #eef2f8 60%, #4338ca 100%)',
  },
  {
    id: 'aurora',
    label: 'Soft Aurora',
    description: 'Lavender, pink & peach',
    icon: Sparkles,
    swatch: 'linear-gradient(135deg, #d8b4fe 0%, #f9a8d4 52%, #fdba74 100%)',
  },
]

export const ThemeSwitcher: React.FC<{ compact?: boolean }> = ({ compact = false }) => {
  const { preference, resolvedTheme, setPreference } = useTheme()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  const CurrentIcon =
    resolvedTheme === 'aurora' ? Sparkles : resolvedTheme === 'light' ? Sun : Moon

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Choose visual theme"
        aria-expanded={open}
        title="Change theme"
        className={`inline-flex items-center gap-2 rounded-xl border border-line bg-surface-2/80 text-fg hover:border-accent/50 transition-all duration-200 hover:-translate-y-0.5 active:scale-95 focus:outline-none focus:ring-2 focus:ring-accent/40 ${
          compact ? 'h-9 w-9 justify-center' : 'h-9 px-3 text-xs font-semibold'
        }`}
      >
        <CurrentIcon className="h-4 w-4 text-accent shrink-0" />
        {!compact && (
          <span className="capitalize hidden sm:inline">
            {preference === 'system' ? 'Auto' : preference === 'aurora' ? 'Aurora' : preference}
          </span>
        )}
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 mt-2 w-60 rounded-2xl surface-card border border-line p-2 z-50 animate-scale-in"
        >
          <p className="px-2.5 pt-1 pb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-muted">
            Appearance
          </p>
          <div className="space-y-1">
            {OPTIONS.map((opt) => {
              const Icon = opt.icon
              const active = preference === opt.id
              return (
                <button
                  key={opt.id}
                  role="menuitemradio"
                  aria-checked={active}
                  onClick={() => {
                    setPreference(opt.id)
                    setOpen(false)
                  }}
                  className={`w-full flex items-center gap-3 px-2.5 py-2 rounded-xl text-left transition-all duration-150 ${
                    active
                      ? 'bg-accent/15 text-fg ring-1 ring-accent/35'
                      : 'text-muted hover:text-fg hover:bg-surface-2/80'
                  }`}
                >
                  <span
                    className="h-7 w-7 rounded-lg border border-line shrink-0 flex items-center justify-center shadow-soft"
                    style={{ background: opt.swatch }}
                  >
                    <Icon
                      className={`h-3.5 w-3.5 ${
                        opt.id === 'light' || opt.id === 'aurora'
                          ? 'text-slate-900'
                          : opt.id === 'system'
                            ? 'text-white drop-shadow'
                            : 'text-[#c6ff3d]'
                      }`}
                    />
                  </span>
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-semibold text-fg leading-tight">{opt.label}</p>
                    <p className="text-[11px] text-muted truncate">{opt.description}</p>
                  </div>
                  {active && <Check className="h-4 w-4 text-accent shrink-0" />}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
