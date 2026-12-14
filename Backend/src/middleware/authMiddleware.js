import jwt from "jsonwebtoken";
import pool, {
  isDbCoolingDown,
  markDbFailure,
  markDbSuccess,
} from "../config/database.js";
import { DEMO_USER_IDS, getJwtSecrets, isDemoMode } from "../config/auth.js";

// Middleware to authenticate JWT tokens
const authenticateToken = async (req, res, next) => {
  try {
    const authHeader = req.headers["authorization"];
    const token = authHeader && authHeader.split(" ")[1];

    if (!token) {
      return res.status(401).json({ error: "Access token required" });
    }

    const { jwtSecret } = getJwtSecrets();
    const decoded = jwt.verify(token, jwtSecret);

    if (!decoded?.id) {
      return res.status(401).json({ error: "Invalid token payload", code: "INVALID_TOKEN" });
    }

    let user = null;
    let dbUnavailable = isDbCoolingDown();

    if (!dbUnavailable) {
      try {
        const result = await pool.query(
          `SELECT 
             e.employee_id, 
             e.employee_code, 
             e.email,
             e.role AS role_id,
             ur.name AS role_name,
             e.is_active,
             e.department AS department_id,
             d.name AS department_name
           FROM employees e
           LEFT JOIN user_roles ur ON ur.id = e.role
           LEFT JOIN departments d ON d.id = e.department
           WHERE e.employee_id = $1`,
          [decoded.id]
        );

        markDbSuccess();
        if (result.rows.length > 0) {
          user = result.rows[0];
        }
      } catch (dbErr) {
        markDbFailure(dbErr);
        dbUnavailable = true;
        console.warn("[AuthMiddleware] Database lookup failed:", dbErr.message);
      }
    }

    if (dbUnavailable) {
      if (isDemoMode() && DEMO_USER_IDS.has(decoded.id) && decoded.role) {
        req.user = {
          id: decoded.id,
          employeeId: decoded.id,
          employeeCode: decoded.employeeCode,
          email: decoded.email,
          role: String(decoded.role).toUpperCase(),
          roleId: decoded.roleId || 4,
          department: decoded.department || "Operations",
          departmentId: decoded.departmentId || 1,
        };
        return next();
      }
      return res.status(503).json({
        error: "Authentication service temporarily unavailable",
      });
    }

    if (!user) {
      if (isDemoMode() && DEMO_USER_IDS.has(decoded.id) && decoded.role) {
        req.user = {
          id: decoded.id,
          employeeId: decoded.id,
          employeeCode: decoded.employeeCode,
          email: decoded.email,
          role: String(decoded.role).toUpperCase(),
          roleId: decoded.roleId || 4,
          department: decoded.department || "Operations",
          departmentId: decoded.departmentId || 1,
        };
        return next();
      }
      return res.status(401).json({ error: "Account not found", code: "INVALID_TOKEN" });
    }

    if (!user.is_active) {
      return res.status(403).json({ error: "Account is inactive" });
    }

    req.user = {
      id: user.employee_id,
      employeeId: user.employee_id,
      employeeCode: user.employee_code,
      email: user.email,
      role: String(user.role_name || decoded.role || "EMPLOYEE").toUpperCase(),
      roleId: user.role_id,
      department: user.department_name || decoded.department || "Operations",
      departmentId: user.department_id,
    };

    return next();
  } catch (error) {
    if (error.name === "TokenExpiredError") {
      return res.status(401).json({ error: "Token expired", code: "TOKEN_EXPIRED" });
    }

    if (error.name === "JsonWebTokenError") {
      return res.status(401).json({ error: "Invalid token", code: "INVALID_TOKEN" });
    }

    return res.status(500).json({ error: "Authentication error" });
  }
};

// Middleware to authorize roles (supports array or spread arguments)
const authorizeRoles = (...roles) => {
  const allowedRoles = roles.flat().map((r) => String(r).toUpperCase());
  return (req, res, next) => {
    if (!req.user) {
      return res.status(401).json({ error: "Unauthorized" });
    }

    if (!allowedRoles.includes(String(req.user.role || "").toUpperCase())) {
      return res.status(403).json({
        error: "Insufficient permissions",
        message: `This action requires one of the following roles: ${allowedRoles.join(", ")}`,
      });
    }

    return next();
  };
};

export { authenticateToken, authorizeRoles };
