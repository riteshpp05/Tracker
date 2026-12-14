import pool from "../config/database.js";
import {
  PROTECTED_ADMIN_CODE,
  PROTECTED_ADMIN_EMAIL,
  PROTECTED_ADMIN_ID,
} from "../config/protectedAccounts.js";

/**
 * Middleware to prevent deletion, deactivation, or role demotion of protected super admin
 */
const protectSuperAdmin = async (req, res, next) => {
  try {
    const targetParam = String(req.params.id || "").trim();
    if (!targetParam) return next();

    let isProtected =
      targetParam.toLowerCase() === PROTECTED_ADMIN_ID.toLowerCase() ||
      targetParam.toUpperCase() === PROTECTED_ADMIN_CODE.toUpperCase();

    if (!isProtected) {
      const lookup = await pool
        .query(
          "SELECT employee_id, employee_code, email FROM employees WHERE employee_id::text = $1 OR UPPER(employee_code) = UPPER($1) LIMIT 1",
          [targetParam]
        )
        .catch(() => ({ rows: [] }));

      const row = lookup.rows[0];
      if (row) {
        isProtected =
          String(row.employee_id).toLowerCase() === PROTECTED_ADMIN_ID.toLowerCase() ||
          String(row.employee_code || "").toUpperCase() === PROTECTED_ADMIN_CODE.toUpperCase() ||
          String(row.email || "").toLowerCase() === PROTECTED_ADMIN_EMAIL.toLowerCase();
      }
    }

    if (!isProtected) return next();

    const isDeactivatingOrDeleting =
      req.method === "DELETE" ||
      req.path.includes("deactivate") ||
      req.body?.isActive === false ||
      Boolean(req.body?.separationDate);

    const isDemotingRole =
      req.body?.role !== undefined &&
      String(req.body.role).toUpperCase() !== "ADMIN" &&
      String(req.body.role) !== "1";

    if (isDeactivatingOrDeleting || isDemotingRole) {
      return res.status(403).json({
        error: "Cannot delete, deactivate, or demote the protected super admin account",
        protected: true,
      });
    }

    return next();
  } catch (err) {
    return next(err);
  }
};

export default protectSuperAdmin;
