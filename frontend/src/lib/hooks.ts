import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import type { GymSettings, Plan } from '../types'

export function usePublicSettings() {
  return useQuery({
    queryKey: ['settings-public'],
    queryFn: async () => (await api.get<GymSettings>('/settings/public')).data,
  })
}

export function usePublicPlans() {
  return useQuery({
    queryKey: ['plans'],
    queryFn: async () => (await api.get<Plan[]>('/plans')).data,
  })
}
