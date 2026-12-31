import React from 'react'

export const Logo: React.FC<{ name?: string; subtitle?: string; size?: 'sm' | 'md' }> = ({
  name = 'MD FITNESS',
  subtitle,
  size = 'md',
}) => (
  <div className="flex items-center gap-2.5 select-none group">
    <div
      className={`${
        size === 'sm' ? 'h-8 w-8' : 'h-9 w-9'
      } rounded-xl btn-primary-themed flex items-center justify-center shrink-0 transition-transform duration-200 group-hover:scale-105`}
    >
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor">
        <path d="M3 9h2v6H3V9zm3-2h2v10H6V7zm10 0h2v10h-2V7zm3 2h2v6h-2V9zm-10 2h6v2H9v-2z" />
      </svg>
    </div>
    <div className="leading-none">
      <div
        className={`font-display font-extrabold tracking-tight uppercase text-fg ${
          size === 'sm' ? 'text-sm' : 'text-base'
        }`}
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
