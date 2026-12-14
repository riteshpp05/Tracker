import express from "express";
import { authenticateToken } from "../middleware/authMiddleware.js";
import { authorizeRoles } from "../middleware/roleAuthMiddleware.js";
import * as taskController from "../controllers/taskController.js";

const router = express.Router();

// =================================================
// GET ROUTES
// =================================================

// Get distinct departments for dropdown
router.get("/departments", authenticateToken, taskController.getDepartments);

// Get tasks filtered by department AND project (for timesheet with project-based filtering)
router.get(
  "/by-department-and-project",
  authenticateToken,
  taskController.getTasksByDepartmentAndProject,
);

// Route alias for backwards compatibility
router.get(
  "/by-departmentId",
  authenticateToken,
  taskController.getTasksByDepartment
);

// Get tasks filtered by department (for timesheet)
router.get(
  "/by-department",
  authenticateToken,
  taskController.getTasksByDepartment
);

// =================================================
// SPECIFIC ROUTES (before /:id)
// =================================================

// Reactivate task (ADMIN & MANAGER)
// Must be before /:id routes to avoid conflict
router.patch(
  "/:id/reactivate",
  authenticateToken,
  authorizeRoles(["ADMIN", "MANAGER"]),
  taskController.reactivateTask
);

// =================================================
// GENERAL ROUTES
// =================================================

// Get all tasks (for admin grid)
router.get("/", authenticateToken, taskController.getAllTasks);

// =================================================
// CRUD ROUTES (Admin & Manager)
// =================================================

// Create a new task
router.post("/", authenticateToken, authorizeRoles(["ADMIN", "MANAGER"]), taskController.createTask);

// Update an existing task
router.put("/:id", authenticateToken, authorizeRoles(["ADMIN", "MANAGER"]), taskController.updateTask);

// Delete a task
router.delete("/:id", authenticateToken, authorizeRoles(["ADMIN", "MANAGER"]), taskController.deleteTask);

export default router;
