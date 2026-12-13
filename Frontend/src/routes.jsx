// src/routes.jsx
import React from "react";
import { Routes, Route, Navigate, Outlet, useLocation } from "react-router-dom";
import Layout from "./components/Layout";
import { Login } from "./components/Login";

// Public Website Components
import { PublicLayout } from "./components/public/PublicLayout";
import { HomePage } from "./components/public/HomePage";
import { AboutPage } from "./components/public/AboutPage";
import { ServicesPage } from "./components/public/ServicesPage";
import { CareersPage } from "./components/public/CareersPage";
import { JobDetailPage } from "./components/public/JobDetailPage";
import { ContactPage } from "./components/public/ContactPage";
import { PrivacyTermsPage } from "./components/public/PrivacyTermsPage";

// Dashboards
import AdminDashboard from "./components/dashboards/AdminDashboard";
import { ManagerDashboard } from "./components/dashboards/ManagerDashboard";
import { EmployeeDashboard } from "./components/dashboards/EmployeeDashboard";
import { HRDashboard } from "./components/dashboards/HRDashboard";

// Admin Management Components
import { UserManagement } from "./components/admin/UserManagement";
import { ClientManagement } from "./components/admin/ClientManagement";
import { ProjectManagement } from "./components/admin/ProjectManagement";
import { AdminTicketManagement } from "./components/admin/AdminTicketManagement";
import { TaskManagement } from "./components/admin/TaskManagement";
import TicketAssignmentPage from "./components/admin/TicketAssignmentPage";
import { AdminTimesheetApproval } from "./components/admin/AdminTimesheetApproval";
import { AdminReports } from "./components/admin/AdminReports";
import { SystemSettings } from "./components/admin/SystemSettings";
import AuditLogsPage from "./components/admin/AuditLogsPage";

// HR Components
import HRRecruitmentPage from "./components/hr/HRRecruitmentPage";

// Manager Components
import ManagerTicketManagement from "./components/manager/ManagerTicketManagement";
import ManagerTicketAssignment from "./components/manager/ManagerTicketAssignment";
import { ManagerTimesheetEntry } from "./components/manager/ManagerTimesheetEntry";
import { TimesheetApproval } from "./components/manager/TimesheetApproval";

// Employee & Shared Self-Service Components
import MyTickets from "./components/employee/MyTickets";
import { EmployeeTimesheetEntry } from "./components/employee/EmployeeTimesheetEntry";
import { TimesheetHistory } from "./components/employee/TimesheetHistory";
import LeaveManagementPage from "./components/employee/LeaveManagementPage";
import ExpenseTravelPage from "./components/employee/ExpenseTravelPage";

// Payroll Components
import PayrollDashboard from "./components/payroll/PayrollDashboard";
import EmployeeSalariesPage from "./components/payroll/EmployeeSalariesPage";
import SalaryStructuresPage from "./components/payroll/SalaryStructuresPage";
import MonthlyPayrollPage from "./components/payroll/MonthlyPayrollPage";
import StatutoryReportsPage from "./components/payroll/StatutoryReportsPage";
import EmployeePayslipsPage from "./components/payroll/EmployeePayslipsPage";
import LocationPoliciesPage from "./components/payroll/LocationPoliciesPage";
import CtcMatchingSimulatorPage from "./components/payroll/CtcMatchingSimulatorPage";
import BulkImportPage from "./components/payroll/BulkImportPage";
import KredilyPilotPage from "./components/payroll/KredilyPilotPage";

// Cloudstine Enterprise Suite Components
import AttendanceDashboard from "./components/attendance/AttendanceDashboard";
import AttendanceMasterPage from "./components/admin/AttendanceMasterPage";
import CompanyHolidaysPage from "./components/enterprise/CompanyHolidaysPage";
import NoticeBoardPage from "./components/enterprise/NoticeBoardPage";
import PolicyDocumentPage from "./components/enterprise/PolicyDocumentPage";

// Common Components
import { Profile } from "./components/common/Profile";
import { Notifications } from "./components/common/Notifications";
import { NotFound } from "./components/common/NotFound";
import { useAuth } from "./hooks/useAuth";

const getDashboardPath = (role) => {
  switch (role) {
    case "ADMIN":
      return "/admin/dashboard";
    case "HR":
      return "/hr/dashboard";
    case "MANAGER":
      return "/manager/dashboard";
    case "EMPLOYEE":
    default:
      return "/employee/dashboard";
  }
};

/**
 * PUBLIC ROUTE COMPONENT
 * - Redirects authenticated users away from login page to their role dashboard
 */
function PublicRoute({ children }) {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-slate-50">
        <div className="text-sm font-semibold text-slate-500 animate-pulse">
          Authenticating Shende Industries Portal...
        </div>
      </div>
    );
  }

  if (user) {
    return <Navigate to={getDashboardPath(user.role)} replace />;
  }

  return <>{children}</>;
}

/**
 * PROTECTED ROUTE COMPONENT
 * - Handles authentication and role-based authorization
 */
function ProtectedRoute({ children, roles }) {
  const { user, isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-slate-50">
        <div className="text-sm font-semibold text-slate-500 animate-pulse">
          Validating Security Credentials...
        </div>
      </div>
    );
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (roles && !roles.includes(user.role)) {
    return <Navigate to={getDashboardPath(user.role)} replace />;
  }

  return <>{children}</>;
}

/**
 * Layout wrapper that renders nested protected routes with <Outlet />
 */
function LayoutWrapper() {
  return (
    <Layout>
      <Outlet />
    </Layout>
  );
}

/**
 * SMART NOTIFICATION REDIRECT COMPONENT
 * Resolves legacy/backend notification links like /app/leaves, /app/expenses, /app/travel
 * to the logged-in user's role-appropriate workspace path.
 */
function SmartRedirect({ section }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  const role = user.role;

  switch (section) {
    case "leaves":
      if (role === "ADMIN") return <Navigate to="/admin/leaves" replace />;
      if (role === "HR") return <Navigate to="/hr/leaves" replace />;
      if (role === "MANAGER") return <Navigate to="/manager/leaves" replace />;
      return <Navigate to="/employee/leaves" replace />;
    case "expenses":
    case "travel":
      if (role === "ADMIN") return <Navigate to="/admin/expenses" replace />;
      if (role === "HR") return <Navigate to="/hr/expenses" replace />;
      if (role === "MANAGER") return <Navigate to="/manager/expenses" replace />;
      return <Navigate to="/employee/expenses" replace />;
    case "recruitment":
      return <Navigate to="/hr/recruitment" replace />;
    case "attendance":
      if (role === "ADMIN" || role === "HR" || role === "MANAGER") return <Navigate to="/admin/attendance" replace />;
      return <Navigate to="/employee/attendance" replace />;
    default:
      return <Navigate to={getDashboardPath(role)} replace />;
  }
}

function RootPortalRedirect() {
  const { user, isLoading } = useAuth();
  if (isLoading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={getDashboardPath(user.role)} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      {/* Root redirect to enterprise workspace portal */}
      <Route path="/" element={<RootPortalRedirect />} />

      {/* ============================================ */}
      {/* PUBLIC CORPORATE WEBSITE (Optional Sub-paths) */}
      {/* ============================================ */}
      <Route element={<PublicLayout />}>
        <Route path="/home" element={<HomePage />} />
        <Route path="/about" element={<Navigate to="/home" replace />} />
        <Route path="/services" element={<Navigate to="/home" replace />} />
        <Route path="/careers" element={<CareersPage />} />
        <Route path="/careers/:slug" element={<JobDetailPage />} />
        <Route path="/contact" element={<Navigate to="/home" replace />} />
        <Route path="/privacy" element={<PrivacyTermsPage />} />
        <Route path="/terms" element={<PrivacyTermsPage />} />
      </Route>

      {/* ============================================ */}
      {/* EMPLOYEE PORTAL AUTHENTICATION */}
      {/* ============================================ */}
      <Route
        path="/login"
        element={
          <PublicRoute>
            <Login />
          </PublicRoute>
        }
      />

      {/* ============================================ */}
      {/* ALL PROTECTED WORKSPACE ROUTES */}
      {/* ============================================ */}
      <Route element={<LayoutWrapper />}>
        {/* ============================================ */}
        {/* EMPLOYEE ROUTES */}
        {/* ============================================ */}
        <Route
          path="/employee/dashboard"
          element={
            <ProtectedRoute roles={["EMPLOYEE"]}>
              <EmployeeDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/my-tickets"
          element={
            <ProtectedRoute roles={["EMPLOYEE"]}>
              <MyTickets />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/timesheet"
          element={
            <ProtectedRoute roles={["EMPLOYEE", "ADMIN", "MANAGER", "HR"]}>
              <EmployeeTimesheetEntry />
            </ProtectedRoute>
          }
        />
        <Route
          path="/timesheet"
          element={
            <ProtectedRoute roles={["EMPLOYEE", "ADMIN", "MANAGER", "HR"]}>
              <EmployeeTimesheetEntry />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/history"
          element={
            <ProtectedRoute roles={["EMPLOYEE"]}>
              <TimesheetHistory />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/leaves"
          element={
            <ProtectedRoute roles={["EMPLOYEE"]}>
              <LeaveManagementPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/expenses"
          element={
            <ProtectedRoute roles={["EMPLOYEE"]}>
              <ExpenseTravelPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/payslips"
          element={
            <ProtectedRoute roles={["EMPLOYEE", "ADMIN", "HR", "MANAGER"]}>
              <EmployeePayslipsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/my-slips"
          element={
            <ProtectedRoute roles={["EMPLOYEE", "ADMIN", "HR", "MANAGER"]}>
              <EmployeePayslipsPage />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* MANAGER ROUTES */}
        {/* ============================================ */}
        <Route
          path="/manager/dashboard"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <ManagerDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/my-tickets"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <MyTickets />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/tickets"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <ManagerTicketManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/assignments"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <ManagerTicketAssignment />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/timesheet"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <EmployeeTimesheetEntry />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/approvals"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <TimesheetApproval />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/leaves"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <LeaveManagementPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/expenses"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <ExpenseTravelPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/history"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <TimesheetHistory />
            </ProtectedRoute>
          }
        />
        <Route
          path="/manager/reports"
          element={
            <ProtectedRoute roles={["MANAGER"]}>
              <AdminReports />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* HR ROUTES */}
        {/* ============================================ */}
        <Route
          path="/hr/dashboard"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <HRDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/hr/recruitment"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <HRRecruitmentPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/recruitment"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <HRRecruitmentPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/recruitment"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <HRRecruitmentPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/hr/leaves"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <LeaveManagementPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/hr/expenses"
          element={
            <ProtectedRoute roles={["HR", "ADMIN"]}>
              <ExpenseTravelPage />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* ADMIN ROUTES */}
        {/* ============================================ */}
        <Route
          path="/admin/dashboard"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <AdminDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/users"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <UserManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/clients"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <ClientManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/projects"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <ProjectManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/tickets"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <AdminTicketManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/tasks"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <TaskManagement />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/assignments"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <TicketAssignmentPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/timesheet-approval"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <AdminTimesheetApproval />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/leaves"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <LeaveManagementPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/expenses"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <ExpenseTravelPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/audit-logs"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <AuditLogsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/reports"
          element={
            <ProtectedRoute roles={["ADMIN", "MANAGER", "HR"]}>
              <AdminReports />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/settings"
          element={
            <ProtectedRoute roles={["ADMIN"]}>
              <SystemSettings />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* PAYROLL ROUTES (ADMIN & HR) */}
        {/* ============================================ */}
        <Route
          path="/admin/payroll"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <PayrollDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/process"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <MonthlyPayrollPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/salaries"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <EmployeeSalariesPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/structures"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <SalaryStructuresPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/reports"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <StatutoryReportsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/locations"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <LocationPoliciesPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/ctc-simulator"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <CtcMatchingSimulatorPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/bulk-import"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <BulkImportPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/payroll/kredily-pilot"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <KredilyPilotPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/payroll/kredily-pilot"
          element={
            <ProtectedRoute roles={["ADMIN", "HR"]}>
              <KredilyPilotPage />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* ATTENDANCE & ENTERPRISE PORTAL ROUTES */}
        {/* ============================================ */}
        <Route
          path="/attendance"
          element={
            <ProtectedRoute>
              <AttendanceDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/employee/attendance"
          element={
            <ProtectedRoute>
              <AttendanceDashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/attendance"
          element={
            <ProtectedRoute roles={["ADMIN", "HR", "MANAGER"]}>
              <AttendanceMasterPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/hr/attendance"
          element={
            <ProtectedRoute roles={["ADMIN", "HR", "MANAGER"]}>
              <AttendanceMasterPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/holidays"
          element={
            <ProtectedRoute>
              <CompanyHolidaysPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/announcements"
          element={
            <ProtectedRoute>
              <NoticeBoardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/documents"
          element={
            <ProtectedRoute>
              <PolicyDocumentPage />
            </ProtectedRoute>
          }
        />

        {/* ============================================ */}
        {/* NOTIFICATION SMART REDIRECTS (/app/*) */}
        {/* ============================================ */}
        <Route path="/app/leaves" element={<SmartRedirect section="leaves" />} />
        <Route path="/app/expenses" element={<SmartRedirect section="expenses" />} />
        <Route path="/app/travel" element={<SmartRedirect section="travel" />} />
        <Route path="/app/recruitment" element={<SmartRedirect section="recruitment" />} />
        <Route path="/app/attendance" element={<SmartRedirect section="attendance" />} />

        {/* ============================================ */}
        {/* COMMON AUTHENTICATED ROUTES */}
        {/* ============================================ */}
        <Route
          path="/profile"
          element={
            <ProtectedRoute>
              <Profile />
            </ProtectedRoute>
          }
        />
        <Route
          path="/notifications"
          element={
            <ProtectedRoute>
              <Notifications />
            </ProtectedRoute>
          }
        />
      </Route>

      {/* ============================================ */}
      {/* 404 CATCH ALL */}
      {/* ============================================ */}
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default AppRoutes;
