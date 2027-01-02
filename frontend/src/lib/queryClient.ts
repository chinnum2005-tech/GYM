import { QueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: true,
      retry: 1,
    },
  },
})

/**
 * Connects to the FastAPI SSE endpoint to invalidate React Query caches whenever
 * an admin updates plans/prices/settings or a payment/membership state changes.
 */
export function useRealtimeSync() {
  useEffect(() => {
    const base = import.meta.env.VITE_API_BASE_URL || '/api/v1'
    const url = `${base}/events/stream`
    let es: EventSource | null = null
    let closed = false

    const connect = () => {
      if (closed) return
      try {
        es = new EventSource(url)
        es.addEventListener('plans_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['plans'] })
          queryClient.invalidateQueries({ queryKey: ['admin-plans'] })
          queryClient.invalidateQueries({ queryKey: ['admin-coupons'] })
        })
        es.addEventListener('settings_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['settings-public'] })
          queryClient.invalidateQueries({ queryKey: ['admin-settings'] })
        })
        es.addEventListener('payment_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
          queryClient.invalidateQueries({ queryKey: ['admin-payments'] })
          queryClient.invalidateQueries({ queryKey: ['admin-memberships'] })
          queryClient.invalidateQueries({ queryKey: ['my-payments'] })
          queryClient.invalidateQueries({ queryKey: ['my-memberships'] })
        })
        es.addEventListener('membership_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
          queryClient.invalidateQueries({ queryKey: ['admin-memberships'] })
          queryClient.invalidateQueries({ queryKey: ['my-memberships'] })
        })
        es.addEventListener('registration_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
          queryClient.invalidateQueries({ queryKey: ['admin-registrations'] })
        })
        es.addEventListener('membership_request_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
          queryClient.invalidateQueries({ queryKey: ['admin-membership-requests'] })
          queryClient.invalidateQueries({ queryKey: ['admin-notifications'] })
          queryClient.invalidateQueries({ queryKey: ['notifications'] })
          queryClient.invalidateQueries({ queryKey: ['my-membership-requests'] })
          queryClient.invalidateQueries({ queryKey: ['access-status'] })
        })
        es.addEventListener('dashboard_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
          queryClient.invalidateQueries({ queryKey: ['admin-notifications'] })
        })
        es.addEventListener('staff_updated', () => {
          queryClient.invalidateQueries({ queryKey: ['admin-staff'] })
          queryClient.invalidateQueries({ queryKey: ['admin-staff-invitations'] })
          queryClient.invalidateQueries({ queryKey: ['admin-dashboard'] })
        })
        es.addEventListener('notification', () => {
          queryClient.invalidateQueries({ queryKey: ['notifications'] })
          queryClient.invalidateQueries({ queryKey: ['admin-notifications'] })
        })
      } catch {
        // Silent fallback to polling/refetch-on-focus
      }
    }

    connect()
    return () => {
      closed = true
      es?.close()
    }
  }, [])
}
