export function formatINR(value: number | string | null | undefined, symbol = '₹'): string {
  const num = Number(value ?? 0)
  if (!Number.isFinite(num)) return `${symbol}0`
  return `${symbol}${num.toLocaleString('en-IN', {
    minimumFractionDigits: num % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })}`
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function humanizeEnum(val: string | null | undefined): string {
  if (!val) return '—'
  return val
    .toLowerCase()
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

export function statusColorClasses(status: string): string {
  switch (status.toUpperCase()) {
    case 'ACTIVE':
    case 'SUCCESS':
    case 'COMPLETED':
    case 'PROCESSED':
      return 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
    case 'PENDING':
    case 'PENDING_PAYMENT':
    case 'CREATED':
    case 'DRAFT':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30'
    case 'SUSPENDED':
    case 'PARTIALLY_REFUNDED':
      return 'bg-orange-500/15 text-orange-300 border-orange-500/30'
    case 'EXPIRED':
    case 'FAILED':
    case 'CANCELLED':
    case 'REFUNDED':
      return 'bg-red-500/15 text-red-400 border-red-500/30'
    default:
      return 'bg-white/10 text-muted border-white/15'
  }
}
