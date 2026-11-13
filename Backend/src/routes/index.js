import express from "express";

// ===============================================
// ROUTE MODULE IMPORTS
// ===============================================

// Authentication & Authorization
import authRoutes from "./authRoutes.js";

// Master Data Management
import employeeRoutes from "./employeeRoutes.js";
import clientRoutes from "./clientRoutes.js";

// Project Management
import projectRoutes from "./projectRoutes.js";
import projectAssignmentRoutes from "./projectAssignmentRoutes.js";
import adminProjectAssignmentRoutes from "./adminProjectAssignmentRoutes.js";

// Ticket Management (Formerly Activity)
import ticketRoutes from "./ticketRoutes.js";
import ticketAssignmentRoutes from "./ticketAssignmentRoutes.js"; // RBA Applied
import managerTicketAssignmentRoutes from "./managerTicketAssignmentRoutes.js"; // RBA Applied

// Task Management
import taskRoutes from "./taskRoutes.js";

// Timesheet Management
import timesheetEntryRoutes from "./timesheetEntryRoutes.js"; // RBA Applied

// Reporting & Analytics
import dashboardRoutes from "./dashboardRoutes.js";
import reportRoutes from "./reportRoutes.js";

// System Management
import settingsRoutes from "./settingsRoutes.js";
import auditRoutes from "./auditRoutes.js";
import notificationRoutes from "./notificationRoutes.js";
import exportRoutes from "./exportRoutes.js";
import timesheetReportRoutes from "./timesheetReportRoutes.js";

// Shende Industries Enterprise Modules
import publicRoutes from "./publicRoutes.js";
import leaveRoutes from "./leaveRoutes.js";
import travelRoutes from "./travelRoutes.js";
import expenseRoutes from "./expenseRoutes.js";
import recruitmentRoutes from "./recruitmentRoutes.js";
import payrollRoutes from "./payrollRoutes.js";
import attendanceRoutes from "./attendanceRoutes.js";
import enterpriseRoutes from "./enterpriseRoutes.js";

const router = express.Router();

// ===============================================
// ROUTE REGISTRATIONS
// ===============================================

// ========================================
// Authentication & Authorization
// ========================================
// Public routes - No authentication required

router.use((req, res, next) => {
  console.log("** Request Received **");

  console.log(`[${new Date().toISOString()}] ${req.method} ${req.url}`);
  next();
});

router.use("/auth", authRoutes);

// ========================================
// Master Data Management
// ========================================
// Protected routes - Authentication required in individual route files
router.use("/employees", employeeRoutes);
router.use("/clients", clientRoutes);

// ========================================
// Project Management
// ========================================
router.use("/projects", projectRoutes);
router.use("/project-assignments", projectAssignmentRoutes);

// Admin assigns managers to projects
// Security: Admin only access
router.use("/admin-project-assignments", adminProjectAssignmentRoutes);

// ========================================
// Ticket Management (Formerly Activity)
// ========================================
router.use("/tickets", ticketRoutes);

// Admin/Manager ticket assignment routes
// Security: Role-based assignment logic
//   - Admin → Employee assignments (ticket_assignments)
//   - Admin → Manager assignments (ticket_manager_scope)
//   - Manager → Employee assignments (ticket_assignments)
//   - Manager → Self-assignment (ticket_manager_scope)
// NEW ENDPOINTS:
//   - GET /all-assignees - Returns all employees + managers (Admin only)
//   - GET /ticket/:ticketId/managers - Returns manager assignments
//   - DELETE /manager-scope/:scopeId - Removes manager assignment (Admin only)
router.use("/ticket-assignments", ticketAssignmentRoutes);

// Manager-specific ticket assignment routes
// Security: Full RBA with project ownership validation
//   - validateSelfOrAdmin: Manager can only see own data
//   - validateAssignmentAuthority: Manager must own project
// NEW ENDPOINTS:
//   - GET /ticket/:ticketId/managers - Returns manager assignments
//   - DELETE /scope/:scopeId - Removes manager assignment (Manager can unassign self)
router.use("/manager-ticket-assignments", managerTicketAssignmentRoutes);

// ========================================
// Task Management
// ========================================
// Internal task definitions for non-project work
router.use("/tasks", taskRoutes);

// ========================================
// Timesheet Management
// ========================================
// Security: Full RBA implemented
//   - validateTimesheetOwnership: Users can only edit own entries
//   - validateApprovalAuthority: Managers approve only their projects
//   - Role-based data filtering in controllers
router.use("/timesheet-entries", timesheetEntryRoutes);

// ========================================
// Reporting & Analytics
// ========================================
router.use("/dashboard", dashboardRoutes);
router.use("/reports", reportRoutes);

// ========================================
// System Management
// ========================================
router.use("/settings", settingsRoutes);
router.use("/audit", auditRoutes);
router.use("/notifications", notificationRoutes);

// ========================================
// Export Routes
// ========================================
router.use("/export", exportRoutes);

router.use("/timesheet-report", timesheetReportRoutes);

// ========================================
// Enterprise Modules
// ========================================
router.use("/public", publicRoutes);
router.use("/leaves", leaveRoutes);
router.use("/travel", travelRoutes);
router.use("/expenses", expenseRoutes);
router.use("/recruitment", recruitmentRoutes);
router.use("/payroll", payrollRoutes);
router.use("/attendance", attendanceRoutes);
router.use("/enterprise", enterpriseRoutes);

if (process.env.NODE_ENV === "development") {
  console.log("[Router] Enterprise API routes mounted with RBAC and security middleware");
}
  console.log("       Admin timesheet report routes:");

  console.log("     • Export Routes:");

  console.log("   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n");
}

// ===============================================
// HEALTH CHECK ROUTE
// ===============================================
router.get("/health", (req, res) => {
  res.json({
    status: "OK",
    timestamp: new Date().toISOString(),
    environment: process.env.NODE_ENV || "development",
    securityLayers: {
      authentication: "JWT Token",
      roleBasedAccess: "ADMIN | MANAGER | EMPLOYEE",
      resourceValidation: "Project/Ticket ownership",
      auditLogging: "Enabled",
    },
    assignmentTables: {
      employeeAssignments: "ticket_assignments",
      managerAssignments: "ticket_manager_scope",
    },
    managerPages: {
      myTickets: "/api/timesheet-entries/my-tickets",
      manageTickets: "/api/tickets/manager/projects-tickets",
      assignTickets:
        "/api/manager-ticket-assignments/:id/projects-with-tickets",
    },
    adminPages: {
      assignTickets: {
        getAllAssignees: "/api/ticket-assignments/all-assignees",
        assignToUser: "/api/ticket-assignments/assign-employee",
        getEmployeeAssignments: "/api/ticket-assignments/:ticketId",
        getManagerAssignments:
          "/api/ticket-assignments/ticket/:ticketId/managers",
        removeEmployeeAssignment: "/api/ticket-assignments/:assignmentId",
        removeManagerAssignment:
          "/api/ticket-assignments/manager-scope/:scopeId",
          timesheetReportRoutes: {
            filterOptions: "/api/timesheet-report/filter-options",
            groupedReport: "/api/timesheet-report/grouped",
            employeeSummary: "/api/timesheet-report/employee-summary",
            projectSummary: "/api/timesheet-report/project-summary",
      },
    },
    },
  });
});

export default router;
