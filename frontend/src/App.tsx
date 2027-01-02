import React from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './context/AuthContext'
import { useRealtimeSync } from './lib/queryClient'
import { Card, LoadingScreen } from './components/ui'

import { CustomerDashLayout, CustomerLayout } from './layouts/CustomerLayout'
import { AdminLayout } from './layouts/AdminLayout'

import { LandingPage } from './pages/customer/LandingPage'
import { PlansPage } from './pages/customer/PlansPage'
import { AuthPage } from './pages/customer/AuthPage'
import { ResetPasswordPage } from './pages/customer/ResetPasswordPage'
import { SubmitRequestPage } from './pages/customer/SubmitRequestPage'
import { ApplicationStatusPage } from './pages/customer/ApplicationStatusPage'
import { CustomerDashboard } from './pages/customer/CustomerDashboard'
import { ProfilePage } from './pages/customer/ProfilePage'
import { PaymentHistoryPage } from './pages/customer/PaymentHistoryPage'
import { MembershipCardPage } from './pages/customer/MembershipCardPage'
import { RenewalPage } from './pages/customer/RenewalPage'
import { NotificationsPage } from './pages/customer/NotificationsPage'
import { VerifyMembershipPage } from './pages/customer/VerifyMembershipPage'
import { SecurityPage } from './pages/shared/SecurityPage'

import { AdminLoginPage } from './pages/admin/AdminLoginPage'
import { AcceptInvitePage } from './pages/admin/AcceptInvitePage'
import { AdminDashboard } from './pages/admin/AdminDashboard'
import { AdminMembershipRequests } from './pages/admin/AdminMembershipRequests'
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

const RequireActiveMember: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, isCustomer, hasActiveMembership, loading } = useAuth()
  if (loading) return <LoadingScreen label="Checking membership access..." />
  if (!isAuthenticated || !isCustomer) return <Navigate to="/login" replace />
  if (!hasActiveMembership) return <Navigate to="/application-status" replace />
  return <>{children}</>
}

const RequireAdmin: React.FC<{ permission?: string; ownerOnly?: boolean; children: React.ReactNode }> = ({
  permission,
  ownerOnly,
  children,
}) => {
  const { isAuthenticated, isAdminOrStaff, isOwner, hasPermission, loading } = useAuth()
  if (loading) return <LoadingScreen label="Checking permissions..." />
  if (!isAuthenticated || !isAdminOrStaff) return <Navigate to="/admin/login" replace />
  if ((ownerOnly && !isOwner) || (permission && !hasPermission(permission))) {
    return (
      <Card className="p-8 text-center max-w-md mx-auto mt-16 space-y-2">
        <h2 className="text-lg font-display font-bold text-white">Permission Denied (403)</h2>
        <p className="text-sm text-muted">
          You do not have permission to access this module. Contact the gym owner if you need access.
        </p>
      </Card>
    )
  }
  return <>{children}</>
}

export const App: React.FC = () => {
  useRealtimeSync()

  return (
    <Routes>
      {/* Public QR verification & Staff invitation acceptance */}
      <Route path="/verify/:code" element={<VerifyMembershipPage />} />
      <Route path="/staff/accept-invite" element={<AcceptInvitePage />} />

      {/* Public Customer Portal */}
      <Route element={<CustomerLayout />}>
        <Route path="/" element={<LandingPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/login" element={<AuthPage initialMode="login" />} />
        <Route path="/register" element={<AuthPage initialMode="register" />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/submit-request" element={<SubmitRequestPage />} />
        {/* Redirect legacy direct /checkout URL cleanly into controlled request workflow */}
        <Route path="/checkout" element={<SubmitRequestPage />} />
      </Route>

      {/* Stage-A & Stage-B Authenticated Customer Portal */}
      <Route
        element={
          <RequireCustomer>
            <CustomerDashLayout />
          </RequireCustomer>
        }
      >
        {/* Stage A: Available to all registered customers / applicants */}
        <Route path="/application-status" element={<ApplicationStatusPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/payments" element={<PaymentHistoryPage />} />
        <Route path="/renew" element={<RenewalPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/security" element={<SecurityPage />} />

        {/* Stage B: Strictly locked until admin confirms payment & activates membership */}
        <Route
          path="/dashboard"
          element={
            <RequireActiveMember>
              <CustomerDashboard />
            </RequireActiveMember>
          }
        />
        <Route
          path="/membership-card"
          element={
            <RequireActiveMember>
              <MembershipCardPage />
            </RequireActiveMember>
          }
        />
      </Route>

      {/* Separate Admin Portal Auth */}
      <Route path="/admin/login" element={<AdminLoginPage />} />

      {/* Protected Admin & Staff Portal with Granular Permission Enforcement */}
      <Route
        path="/admin"
        element={
          <RequireAdmin>
            <AdminLayout />
          </RequireAdmin>
        }
      >
        <Route
          index
          element={
            <RequireAdmin permission="view_dashboard">
              <AdminDashboard />
            </RequireAdmin>
          }
        />
        <Route
          path="membership-requests"
          element={
            <RequireAdmin permission="view_membership_requests">
              <AdminMembershipRequests />
            </RequireAdmin>
          }
        />
        <Route
          path="customers"
          element={
            <RequireAdmin permission="view_customers">
              <AdminCustomers />
            </RequireAdmin>
          }
        />
        <Route
          path="registrations"
          element={
            <RequireAdmin permission="view_membership_requests">
              <AdminRegistrations />
            </RequireAdmin>
          }
        />
        <Route
          path="memberships"
          element={
            <RequireAdmin permission="manage_memberships">
              <AdminMemberships />
            </RequireAdmin>
          }
        />
        <Route
          path="payments"
          element={
            <RequireAdmin permission="view_payments">
              <AdminPayments />
            </RequireAdmin>
          }
        />
        <Route
          path="plans"
          element={
            <RequireAdmin permission="view_membership_plans">
              <AdminPlans />
            </RequireAdmin>
          }
        />
        <Route
          path="coupons"
          element={
            <RequireAdmin permission="manage_discounts">
              <AdminCoupons />
            </RequireAdmin>
          }
        />
        <Route
          path="reports"
          element={
            <RequireAdmin permission="view_reports">
              <AdminReports />
            </RequireAdmin>
          }
        />
        <Route
          path="notifications"
          element={
            <RequireAdmin permission="send_notifications">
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
            <RequireAdmin permission="view_audit_logs">
              <AdminAuditLogs />
            </RequireAdmin>
          }
        />
        <Route
          path="settings"
          element={
            <RequireAdmin permission="manage_gym_settings">
              <AdminSettings />
            </RequireAdmin>
          }
        />
        <Route path="security" element={<SecurityPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default App
