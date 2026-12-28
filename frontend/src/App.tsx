import React from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './context/AuthContext'
import { useRealtimeSync } from './lib/queryClient'
import { LoadingScreen } from './components/ui'

import { CustomerDashLayout, CustomerLayout } from './layouts/CustomerLayout'
import { AdminLayout } from './layouts/AdminLayout'

import { LandingPage } from './pages/customer/LandingPage'
import { PlansPage } from './pages/customer/PlansPage'
import { AuthPage } from './pages/customer/AuthPage'
import { CheckoutPage } from './pages/customer/CheckoutPage'
import { CustomerDashboard } from './pages/customer/CustomerDashboard'
import { ProfilePage } from './pages/customer/ProfilePage'
import { PaymentHistoryPage } from './pages/customer/PaymentHistoryPage'
import { MembershipCardPage } from './pages/customer/MembershipCardPage'
import { RenewalPage } from './pages/customer/RenewalPage'
import { NotificationsPage } from './pages/customer/NotificationsPage'
import { VerifyMembershipPage } from './pages/customer/VerifyMembershipPage'

import { AdminLoginPage } from './pages/admin/AdminLoginPage'
import { AdminDashboard } from './pages/admin/AdminDashboard'
import { AdminCustomers } from './pages/admin/AdminCustomers'
import { AdminPlans } from './pages/admin/AdminPlans'
import { AdminCoupons } from './pages/admin/AdminCoupons'
import { AdminPayments } from './pages/admin/AdminPayments'
import { AdminRegistrations } from './pages/admin/AdminRegistrations'
import { AdminMemberships } from './pages/admin/AdminMemberships'
import { AdminReports } from './pages/admin/AdminReports'
import { AdminNotifications } from './pages/admin/AdminNotifications'
import { AdminStaff } from './pages/admin/AdminStaff'
import { AdminAuditLogs } from './pages/admin/AdminAuditLogs'
import { AdminSettings } from './pages/admin/AdminSettings'

const RequireCustomer: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, isCustomer, loading } = useAuth()
  if (loading) return <LoadingScreen label="Checking session..." />
  if (!isAuthenticated || !isCustomer) return <Navigate to="/login" replace />
  return <>{children}</>
}

const RequireAdmin: React.FC<{ ownerOnly?: boolean; children: React.ReactNode }> = ({
  ownerOnly,
  children,
}) => {
  const { isAuthenticated, isAdminOrStaff, isOwner, loading } = useAuth()
  if (loading) return <LoadingScreen label="Checking permissions..." />
  if (!isAuthenticated || !isAdminOrStaff) return <Navigate to="/admin/login" replace />
  if (ownerOnly && !isOwner) return <Navigate to="/admin" replace />
  return <>{children}</>
}

export const App: React.FC = () => {
  useRealtimeSync()

  return (
    <Routes>
      {/* Public QR verification */}
      <Route path="/verify/:code" element={<VerifyMembershipPage />} />

      {/* Public Customer Portal */}
      <Route element={<CustomerLayout />}>
        <Route path="/" element={<LandingPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/login" element={<AuthPage initialMode="login" />} />
        <Route path="/register" element={<AuthPage initialMode="register" />} />
        <Route path="/checkout" element={<CheckoutPage />} />
      </Route>

      {/* Authenticated Customer Portal */}
      <Route
        element={
          <RequireCustomer>
            <CustomerDashLayout />
          </RequireCustomer>
        }
      >
        <Route path="/dashboard" element={<CustomerDashboard />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/payments" element={<PaymentHistoryPage />} />
        <Route path="/membership-card" element={<MembershipCardPage />} />
        <Route path="/renew" element={<RenewalPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
      </Route>

      {/* Separate Admin Portal Auth */}
      <Route path="/admin/login" element={<AdminLoginPage />} />

      {/* Protected Admin & Staff Portal */}
      <Route
        path="/admin"
        element={
          <RequireAdmin>
            <AdminLayout />
          </RequireAdmin>
        }
      >
        <Route index element={<AdminDashboard />} />
        <Route path="customers" element={<AdminCustomers />} />
        <Route path="registrations" element={<AdminRegistrations />} />
        <Route path="memberships" element={<AdminMemberships />} />
        <Route path="payments" element={<AdminPayments />} />
        <Route path="plans" element={<AdminPlans />} />
        <Route path="coupons" element={<AdminCoupons />} />
        <Route path="reports" element={<AdminReports />} />
        <Route
          path="notifications"
          element={
            <RequireAdmin ownerOnly>
              <AdminNotifications />
            </RequireAdmin>
          }
        />
        <Route
          path="staff"
          element={
            <RequireAdmin ownerOnly>
              <AdminStaff />
            </RequireAdmin>
          }
        />
        <Route
          path="audit-logs"
          element={
            <RequireAdmin ownerOnly>
              <AdminAuditLogs />
            </RequireAdmin>
          }
        />
        <Route
          path="settings"
          element={
            <RequireAdmin ownerOnly>
              <AdminSettings />
            </RequireAdmin>
          }
        />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default App
