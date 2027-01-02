import React from 'react'

/**
 * Official MD Fitness gold circular emblem (`/md-fitness-mark.png`),
 * cropped with a smooth anti-aliased circular mask from the full brand logo (`/md-fitness-logo.jpg`).
 */
export const LogoMark: React.FC<{ size?: 'sm' | 'md' | 'lg'; className?: string }> = ({
  size = 'md',
  className = '',
}) => {
  const dims =
    size === 'sm'
      ? 'h-10 w-10'
      : size === 'lg'
        ? 'h-16 w-16'
        : 'h-12 w-12'

  return (
    <div
      className={`${dims} rounded-full ring-1 ring-amber-400/35 shadow-soft flex items-center justify-center shrink-0 overflow-hidden bg-black transition-all duration-200 group-hover:scale-105 ${className}`}
      aria-hidden="true"
    >
      <img
        src="/md-fitness-mark.png"
        alt="MD Fitness Logo"
        className="h-full w-full object-cover"
      />
    </div>
  )
}

export const Logo: React.FC<{ name?: string; subtitle?: string; size?: 'sm' | 'md' | 'lg' }> = ({
  name = 'MD FITNESS',
  subtitle,
  size = 'md',
}) => {
  const parts = name.trim().split(/\s+/)
  const hasTwoWords = parts.length === 2 && parts[0].toUpperCase() === 'MD'

  return (
    <div className="flex items-center gap-2.5 select-none group">
      <LogoMark size={size} />
      <div className="leading-none">
        <div
          className={`font-display font-extrabold tracking-tight uppercase text-fg flex items-baseline gap-1 ${
            size === 'sm' ? 'text-[15px]' : size === 'lg' ? 'text-xl' : 'text-[17px]'
          }`}
        >
          {hasTwoWords ? (
            <>
              <span>{parts[0]}</span>
              <span className="font-semibold tracking-[0.06em] accent-gradient-text">{parts[1]}</span>
            </>
          ) : (
            <span>{name}</span>
          )}
        </div>
        {subtitle && (
          <div className="text-[10px] font-semibold tracking-[0.18em] uppercase text-muted mt-0.5">
            {subtitle}
          </div>
        )}
      </div>
    </div>
  )
}
