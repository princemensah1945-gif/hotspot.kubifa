import { Navigate, Route, Routes } from 'react-router-dom'

import { AlertsPage } from '@/alerts/pages/AlertsPage'
import { DashboardPage } from '@/dashboard/pages/DashboardPage'
import { LoginPage } from '@/auth/pages/LoginPage'
import { BranchesPage } from '@/branches/pages/BranchesPage'
import { GuestOnly } from '@/core/guards/GuestOnly'
import { RequireAuth } from '@/core/guards/RequireAuth'
import { AdminLayout } from '@/core/layout/admin_layout/AdminLayout'
import { DevicesPage } from '@/devices/pages/DevicesPage'
import { DeviceDetailsPage } from '@/devices/pages/DeviceDetailsPage'
import { FinancePage } from '@/finance/pages/FinancePage'
import { MainLayout } from '@/core/layout/main_layout/MainLayout'
import { BranchPortalPage } from '@/plans/pages/BranchPortalPage'
import { HomePage } from '@/plans/pages/HomePage'
import { LegacyPortalRedirect } from '@/plans/pages/LegacyPortalRedirect'
import { PlansPage } from '@/plans/pages/PlansPage'
import { RadiusPage } from '@/radius/pages/RadiusPage'
import { SchedulesLogsPage } from '@/schedules/pages/SchedulesLogsPage'
import { LiveSessionsPage } from '@/sessions/pages/LiveSessionsPage'
import { SessionPage } from '@/sessions/pages/SessionPage'
import { StatusPage } from '@/sessions/pages/StatusPage'
import { TemplatesPage } from '@/templates/pages/TemplatesPage'
import { VouchersPage } from '@/vouchers/pages/VouchersPage'
import { VpnPage } from '@/vpn/pages/VpnPage'

export function App() {
  return (
    <Routes>
      <Route element={<MainLayout />}>
        <Route path="/" element={<HomePage />} />
        {/* Public branch portal: slug + 32-char portal key, no admin Login. */}
        <Route path="/:branchSlug/:portalKey" element={<BranchPortalPage />} />
        {/* ExpressPay return: signed payment context in the path because
            ExpressPay appends its own ?order-id=&token= query string. */}
        <Route
          path="/:branchSlug/:portalKey/pay/:paymentRef/:paymentToken"
          element={<BranchPortalPage />}
        />
        {/* Where the router drops the customer after a successful login. */}
        <Route
          path="/:branchSlug/:portalKey/session"
          element={<SessionPage />}
        />
        {/* Temporary backward-compatible redirect from sequential /b/<id>. */}
        <Route path="/b/:branchId/*" element={<LegacyPortalRedirect />} />
      </Route>

      {/* External HTTPS status page: no admin header/footer/card. */}
      <Route path="/status" element={<StatusPage />} />

      <Route element={<GuestOnly />}>
        <Route path="/login" element={<LoginPage />} />
      </Route>

      <Route element={<RequireAuth />}>
        <Route element={<AdminLayout />}>
          <Route path="/branches" element={<BranchesPage />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/devices/:publicId" element={<DeviceDetailsPage />} />
          <Route path="/sessions" element={<LiveSessionsPage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/schedules" element={<SchedulesLogsPage />} />
          <Route path="/templates" element={<TemplatesPage />} />
          <Route path="/radius" element={<RadiusPage />} />
          <Route path="/plans" element={<PlansPage />} />
          <Route path="/vouchers" element={<VouchersPage />} />
          <Route path="/vpn" element={<VpnPage />} />
          <Route path="/finance" element={<FinancePage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
