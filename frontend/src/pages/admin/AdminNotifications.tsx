import React, { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { api, extractErrorMessage } from '../../lib/api'
import { useToast } from '../../context/ToastContext'
import { Button, Card, Input, Select, Textarea } from '../../components/ui'

export const AdminNotifications: React.FC = () => {
  const toast = useToast()
  const [title, setTitle] = useState('')
  const [message, setMessage] = useState('')
  const [type, setType] = useState('ANNOUNCEMENT')
  const [audience, setAudience] = useState('ALL_CUSTOMERS')
  const [days, setDays] = useState('7')

  const sendMut = useMutation({
    mutationFn: async () =>
      (
        await api.post<{ message: string }>('/admin/notifications/send', {
          title,
          message,
          notification_type: type,
          audience,
          expiring_within_days: Number(days) || 7,
        })
      ).data,
    onSuccess: (res) => {
      toast.success(res.message)
      setTitle('')
      setMessage('')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-display font-bold text-white">Announcements & Reminders</h1>
        <p className="text-sm text-muted mt-0.5">Send gym announcements, special offers, or expiry reminders to members.</p>
      </div>

      <Card className="p-6">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            sendMut.mutate()
          }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Select label="Notification Type" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="ANNOUNCEMENT">Announcement</option>
              <option value="OFFER">Special Offer</option>
              <option value="EXPIRY_REMINDER">Expiry Reminder</option>
              <option value="SYSTEM">System Update</option>
            </Select>
            <Select label="Target Audience" value={audience} onChange={(e) => setAudience(e.target.value)}>
              <option value="ALL_CUSTOMERS">All Registered Customers</option>
              <option value="ACTIVE_MEMBERS">Active Members Only</option>
              <option value="EXPIRING_SOON">Members Expiring Soon</option>
            </Select>
          </div>
          {audience === 'EXPIRING_SOON' && (
            <Input label="Expiring Within (Days)" type="number" min={1} max={90} value={days} onChange={(e) => setDays(e.target.value)} />
          )}
          <Input label="Title" placeholder="Holiday Hours / New Strength Zone..." value={title} onChange={(e) => setTitle(e.target.value)} required />
          <Textarea label="Message" rows={4} placeholder="Write the notification message..." value={message} onChange={(e) => setMessage(e.target.value)} required />
          <Button type="submit" loading={sendMut.isPending}>
            <Send className="h-4 w-4" /> Send Notification
          </Button>
        </form>
      </Card>
    </div>
  )
}
