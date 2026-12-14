// src/routes.jsx
import React, { Suspense, lazy } from "react";
import { Routes, Route, Navigate, Outlet, useLocation } from "react-router-dom";
import Layout from "./components/Layout";
import { Login } from "./components/Login";
import { PublicLayout } from "./components/public/PublicLayout";
import { useAuth } from "./hooks/useAuth";

const lazyNamed = (loader, exportName) =>
  lazy(() => loader().then((mod) => ({ default: mod[exportName] })));

// Public Website Components
const HomePage = lazyNamed(() => import("./components/public/HomePage"), "HomePage");
const CareersPage = lazyNamed(() => import("./components/public/CareersPage"), "CareersPage");
const JobDetailPage = lazyNamed(() => import("./components/public/JobDetailPage"), "JobDetailPage");
const PrivacyTermsPage = lazyNamed(() => import("./components/public/PrivacyTermsPage"), "PrivacyTermsPage");

// Dashboards
const AdminDashboard = lazy(() => import("./components/dashboards/AdminDashboard"));
const ManagerDashboard = lazyNamed(() => import("./components/dashboards/ManagerDashboard"), "ManagerDashboard");
const EmployeeDashboard = lazyNamed(() => import("./components/dashboards/EmployeeDashboard"), "EmployeeDashboard");
const HRDashboard = lazyNamed(() => import("./components/dashboards/HRDashboard"), "HRDashboard");

// Admin Management Components
const UserManagement = lazyNamed(() => import("./components/admin/UserManagement"), "UserManagement");
const ClientManagement = lazyNamed(() => import("./components/admin/ClientManagement"), "ClientManagement");
const ProjectManagement = lazyNamed(() => import("./components/admin/ProjectManagement"), "ProjectManagement");
const AdminTicketManagement = lazyNamed(() => import("./components/admin/AdminTicketManagement"), "AdminTicketManagement");
const TaskManagement = lazyNamed(() => import("./components/admin/TaskManagement"), "TaskManagement");
const TicketAssignmentPage = lazy(() => import("./components/admin/TicketAssignmentPage"));
const AdminTimesheetApproval = lazyNamed(() => import("./components/admin/AdminTimesheetApproval"), "AdminTimesheetApproval");
const AdminReports = lazyNamed(() => import("./components/admin/AdminReports"), "AdminReports");
const SystemSettings = lazyNamed(() => import("./components/admin/SystemSettings"), "SystemSettings");
const AuditLogsPage = lazy(() => import("./components/admin/AuditLogsPage"));

// HR Components
const HRRecruitmentPage = lazy(() => import("./components/hr/HRRecruitmentPage"));

// Manager Components
const ManagerTicketManagement = lazy(() => import("./components/manager/ManagerTicketManagement"));
const ManagerTicketAssignment = lazy(() => import("./components/manager/ManagerTicketAssignment"));
const TimesheetApproval = lazyNamed(() => import("./components/manager/TimesheetApproval"), "TimesheetApproval");

// Employee & Shared Self-Service Components
const MyTickets = lazy(() => import("./components/employee/MyTickets"));
const EmployeeTimesheetEntry = lazyNamed(() => import("./components/employee/EmployeeTimesheetEntry"), "EmployeeTimesheetEntry");
const TimesheetHistory = lazyNamed(() => import("./components/employee/TimesheetHistory"), "TimesheetHistory");
const LeaveManagementPage = lazy(() => import("./components/employee/LeaveManagementPage"));
const ExpenseTravelPage = lazy(() => import("./components/employee/ExpenseTravelPage"));

// Payroll Components
const PayrollDashboard = lazy(() => import("./components/payroll/PayrollDashboard"));
const EmployeeSalariesPage = lazy(() => import("./components/payroll/EmployeeSalariesPage"));
const SalaryStructuresPage = lazy(() => import("./components/payroll/SalaryStructuresPage"));
const MonthlyPayrollPage = lazy(() => import("./components/payroll/MonthlyPayrollPage"));
const StatutoryReportsPage = lazy(() => import("./components/payroll/StatutoryReportsPage"));
const EmployeePayslipsPage = lazy(() => import("./components/payroll/EmployeePayslipsPage"));
const LocationPoliciesPage = lazy(() => import("./components/payroll/LocationPoliciesPage"));
const CtcMatchingSimulatorPage = lazy(() => import("./components/payroll/CtcMatchingSimulatorPage"));
const BulkImportPage = lazy(() => import("./components/payroll/BulkImportPage"));
const KredilyPilotPage = lazy(() => import("./components/payroll/KredilyPilotPage"));

// Cloudstine Enterprise Suite Components
const AttendanceDashboard = lazy(() => import("./components/attendance/AttendanceDashboard"));
const AttendanceMasterPage = lazy(() => import("./components/admin/AttendanceMasterPage"));
const CompanyHolidaysPage = lazy(() => import("./components/enterprise/CompanyHolidaysPage"));
const NoticeBoardPage = lazy(() => import("./components/enterprise/NoticeBoardPage"));
const PolicyDocumentPage = lazy(() => import("./components/enterprise/PolicyDocumentPage"));

// Common Components
const Profile = lazyNamed(() => import("./components/common/Profile"), "Profile");
const Notifications = lazyNamed(() => import("./components/common/Notifications"), "Notifications");
const NotFound = lazyNamed(() => import("./components/common/NotFound"), "NotFound");

function RouteFallback() {
  return (
    <div className="flex items-center justify-center min-h-[50vh] p-6">
      <div className="flex items-center gap-2.5 text-xs font-medium text-slate-500">
        <div className="h-4 w-4 animate-spin rounded-full border-2 border-[#6558D9] border-t-transparent" />
        <span>Loading workspace view...</span>
      </div>
    </div>
  );
}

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
      <Suspense fallback={<RouteFallback />}>
        <Outlet />
      </Suspense>
    </Layout>
  );
}

/**
 * SMART NOTIFICATION REDIRECT COMPONENT
 * Resolves legacy/backend notification links like /app/leaves, /app/expenses, /app/travel
 * to the logged-in user's role-appropriate workspace path.
 */
function SmartRedirect({ section }) {
  const { user, isLoading } = useAuth();
  if (isLoading) return null;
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
      if (role === "ADMIN" || role === "HR") return <Navigate to="/hr/recruitment" replace />;
      return <Navigate to={getDashboardPath(role)} replace />;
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
    <Suspense fallback={<RouteFallback />}>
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
        <Route path="/privacy" element={<PrivacyTermsPage mode="privacy" />} />
        <Route path="/terms" element={<PrivacyTermsPage mode="terms" />} />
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
    </Suspense>
  );
}

export default AppRoutes;
