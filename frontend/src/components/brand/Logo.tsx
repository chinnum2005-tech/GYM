import React from 'react'

export const DEFAULT_LOGO_SRC = '/logo.png'

export const Logo: React.FC<{
  name?: string
  subtitle?: string
  size?: 'sm' | 'md' | 'lg'
  src?: string | null
}> = ({ name = 'MD FITNESS', subtitle, size = 'md', src }) => {
  const imgSize =
    size === 'sm' ? 'h-9 w-9' : size === 'lg' ? 'h-14 w-14' : 'h-10 w-10'
  const textSize =
    size === 'sm' ? 'text-sm' : size === 'lg' ? 'text-xl' : 'text-base'

  return (
    <div className="flex items-center gap-2.5 select-none group">
      <img
        src={src || DEFAULT_LOGO_SRC}
        alt={`${name} logo`}
        onError={(e) => {
          const target = e.currentTarget
          if (!target.src.endsWith(DEFAULT_LOGO_SRC)) {
            target.src = DEFAULT_LOGO_SRC
          }
        }}
        className={`${imgSize} rounded-full object-cover shrink-0 shadow-soft transition-transform duration-200 group-hover:scale-105`}
      />
      <div className="leading-none">
        <div
          className={`font-display font-extrabold tracking-tight uppercase text-fg ${textSize}`}
        >
          {name}
        </div>
        {subtitle && (
          <div className="text-[10px] font-semibold tracking-[0.16em] uppercase text-accent mt-0.5">
            {subtitle}
          </div>
        )}
      </div>
    </div>
  )
}
