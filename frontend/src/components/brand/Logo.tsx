import React from 'react'

export const Logo: React.FC<{ name?: string; subtitle?: string; size?: 'sm' | 'md' }> = ({
  name = 'APEX IRON',
  subtitle,
  size = 'md',
}) => (
  <div className="flex items-center gap-2.5 select-none">
    <div
      className={`${
        size === 'sm' ? 'h-8 w-8' : 'h-9 w-9'
      } rounded-xl bg-accent flex items-center justify-center text-obsidian shrink-0 shadow-glow`}
    >
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor">
        <path d="M3 9h2v6H3V9zm3-2h2v10H6V7zm10 0h2v10h-2V7zm3 2h2v6h-2V9zm-10 2h6v2H9v-2z" />
      </svg>
    </div>
    <div className="leading-none">
      <div
        className={`font-display font-bold tracking-wider uppercase text-white ${
          size === 'sm' ? 'text-sm' : 'text-base'
        }`}
      >
        {name}
      </div>
      {subtitle && (
        <div className="text-[10px] font-medium tracking-[0.16em] uppercase text-accent mt-0.5">
          {subtitle}
        </div>
      )}
    </div>
  </div>
)
