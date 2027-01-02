import type { Plan } from '../types'

export const PLAN_CATEGORY_META: Record<
  string,
  { label: string; group: 'REGULAR' | 'PT'; subtitle: string }
> = {
  STRENGTH: {
    label: 'Strength',
    group: 'REGULAR',
    subtitle: 'Regular Gym Membership • Full strength floor & free weights',
  },
  CROSSFIT: {
    label: 'CrossFit',
    group: 'REGULAR',
    subtitle: 'Regular Gym Membership • Functional rig, turf & conditioning',
  },
  PT_STANDARD: {
    label: 'PT Standard',
    group: 'PT',
    subtitle: 'Personal Training • Dedicated 1-on-1 certified coaching',
  },
  PT_TRANSFORMATION: {
    label: 'Transformation Premium',
    group: 'PT',
    subtitle: 'Personal Training • Coaching, nutrition & daily accountability',
  },
  GENERAL: {
    label: 'General Plans',
    group: 'REGULAR',
    subtitle: 'Custom MD Fitness membership options',
  },
}

export const PLAN_CATEGORY_ORDER = [
  'STRENGTH',
  'CROSSFIT',
  'PT_STANDARD',
  'PT_TRANSFORMATION',
  'GENERAL',
]

export const PLAN_CATEGORY_OPTIONS = [
  { value: 'STRENGTH', label: 'Regular – Strength' },
  { value: 'CROSSFIT', label: 'Regular – CrossFit' },
  { value: 'PT_STANDARD', label: 'Personal Training – Standard' },
  { value: 'PT_TRANSFORMATION', label: 'Personal Training – Transformation Premium' },
  { value: 'GENERAL', label: 'General' },
]

export function getCategoryLabel(category?: string | null): string {
  const key = (category || 'GENERAL').toUpperCase()
  return PLAN_CATEGORY_META[key]?.label || key.replace(/_/g, ' ')
}

export function formatDurationLabel(days: number): string {
  if (days === 30) return '1 Month (30 Days)'
  if (days === 90) return '3 Months (90 Days)'
  if (days === 180) return '6 Months (180 Days)'
  if (days === 365) return '12 Months (365 Days)'
  return `${days} Days`
}

export function groupPlansByCategory(plans: Plan[] = []): Array<{
  key: string
  label: string
  subtitle: string
  group: 'REGULAR' | 'PT'
  plans: Plan[]
}> {
  const map = new Map<string, Plan[]>()
  for (const p of plans) {
    const key = (p.category || 'GENERAL').toUpperCase()
    const bucket = map.get(key) || []
    bucket.push(p)
    map.set(key, bucket)
  }

  const orderedKeys = [
    ...PLAN_CATEGORY_ORDER.filter((k) => map.has(k)),
    ...Array.from(map.keys()).filter((k) => !PLAN_CATEGORY_ORDER.includes(k)),
  ]

  return orderedKeys.map((key) => ({
    key,
    label: PLAN_CATEGORY_META[key]?.label || key.replace(/_/g, ' '),
    subtitle: PLAN_CATEGORY_META[key]?.subtitle || '',
    group: PLAN_CATEGORY_META[key]?.group || 'REGULAR',
    plans: map.get(key) || [],
  }))
}
