import React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCheck } from 'lucide-react'
import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { Button, Card, EmptyState, LoadingScreen } from '../../components/ui'
import type { NotificationItem } from '../../types'

export const NotificationsPage: React.FC = () => {
  const qc = useQueryClient()
  const { data: items, isLoading } = useQuery({
    queryKey: ['notifications'],
    queryFn: async () => (await api.get<NotificationItem[]>('/notifications')).data,
  })

  const markRead = useMutation({
    mutationFn: async (id: string) => api.post(`/notifications/${id}/read`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  })

  const markAll = useMutation({
    mutationFn: async () => api.post('/notifications/read-all'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  })

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-display font-bold text-white">Notifications</h1>
          <p className="text-sm text-muted mt-0.5">Payment confirmations, renewals, offers, and gym announcements.</p>
        </div>
        {items && items.some((i) => !i.is_read) && (
          <Button variant="secondary" size="sm" onClick={() => markAll.mutate()}>
            <CheckCheck className="h-4 w-4" /> Mark all read
          </Button>
        )}
      </div>

      <Card className="overflow-hidden divide-y divide-line">
        {isLoading ? (
          <LoadingScreen />
        ) : !items?.length ? (
          <EmptyState icon={<Bell className="h-5 w-5" />} title="No notifications" description="Updates from your gym will appear here." />
        ) : (
          items.map((n) => (
            <div key={n.id} className={`p-5 flex items-start justify-between gap-4 ${!n.is_read ? 'bg-accent/[0.03]' : ''}`}>
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  {!n.is_read && <span className="h-2 w-2 rounded-full bg-accent" />}
                  <h3 className="text-sm font-semibold text-white">{n.title}</h3>
                </div>
                <p className="text-xs text-muted leading-relaxed">{n.message}</p>
                <p className="text-[11px] text-muted/70">{formatDateTime(n.created_at)}</p>
              </div>
              {!n.is_read && (
                <Button variant="ghost" size="sm" onClick={() => markRead.mutate(n.id)}>
                  Mark read
                </Button>
              )}
            </div>
          ))
        )}
      </Card>
    </div>
  )
}
