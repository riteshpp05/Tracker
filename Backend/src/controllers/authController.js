import bcrypt from "bcryptjs";
import jwt from "jsonwebtoken";
import pool, {
  isDbCoolingDown,
  markDbFailure,
  markDbSuccess,
} from "../config/database.js";
import { DEMO_USERS, getJwtSecrets, isDemoMode } from "../config/auth.js";

const buildTokenResponse = (user) => {
  const { jwtSecret, jwtRefreshSecret } = getJwtSecrets();
  const roleName = String(user.role_name || user.role || "EMPLOYEE").toUpperCase();
  const roleId =
    user.role_id ||
    (roleName === "ADMIN" ? 1 : roleName === "HR" ? 2 : roleName === "MANAGER" ? 3 : 4);
  const departmentName = user.department_name || user.department || "Operations";
  const departmentId = user.department_id || 1;

  const accessToken = jwt.sign(
    {
      id: user.employee_id,
      employeeCode: user.employee_code,
      email: user.email,
      role: roleName,
      roleId,
      department: departmentName,
      departmentId,
    },
    jwtSecret,
    { expiresIn: process.env.JWT_EXPIRE || "8h" }
  );

  const refreshToken = jwt.sign(
    { id: user.employee_id, email: user.email },
    jwtRefreshSecret,
    { expiresIn: process.env.JWT_REFRESH_EXPIRE || "7d" }
  );

  return {
    accessToken,
    refreshToken,
    user: {
      id: user.employee_id,
      employeeCode: user.employee_code,
      name: user.name || `${user.first_name} ${user.last_name}`.trim(),
      first_name: user.first_name,
      last_name: user.last_name,
      email: user.email,
      role: roleName,
      roleId,
      department: departmentName,
      departmentId,
      designation: user.designation,
    },
  };
};

// ------------------------------------
// Login Controller
// ------------------------------------
export const login = async (req, res) => {
  try {
    const { email, password } = req.body || {};
    const cleanEmail = String(email || "").trim().toLowerCase();

    if (!cleanEmail || !password || typeof password !== "string") {
      return res.status(400).json({ error: "Email and password are required" });
    }

    const demoEnabled = isDemoMode();
    const demoUser = demoEnabled ? DEMO_USERS[cleanEmail] : null;

    let dbUser = null;
    let dbUnavailable = isDbCoolingDown();

    if (!dbUnavailable) {
      try {
        const query = `
          SELECT
            e.employee_id,
            e.employee_code,
            e.first_name,
            e.last_name,
            e.email,
            e.password_hash,
            e.role AS role_id,
            ur.name AS role_name,
            e.department AS department_id,
            d.name AS department_name,
            e.designation,
            e.is_active
          FROM employees e
          LEFT JOIN user_roles ur ON ur.id = e.role
          LEFT JOIN departments d ON d.id = e.department
          WHERE LOWER(e.email) = LOWER($1)
        `;
        const result = await pool.query(query, [cleanEmail]);
        markDbSuccess();
        dbUser = result.rows[0] || null;
      } catch (dbErr) {
        markDbFailure(dbErr);
        dbUnavailable = true;
        console.warn("[Auth] Database query failed during login:", dbErr.message);
      }
    }

    // Env-gated Demo Mode fallback ONLY when DB is unreachable/unseeded and credentials match demo account
    if (dbUnavailable) {
      if (demoUser && password === "password123") {
        return res.json(buildTokenResponse(demoUser));
      }
      return res.status(503).json({
        error: "Authentication service temporarily unavailable",
      });
    }

    if (!dbUser) {
      if (demoUser && password === "password123") {
        return res.json(buildTokenResponse(demoUser));
      }
      return res.status(401).json({ error: "Invalid credentials" });
    }

    if (!dbUser.is_active) {
      return res.status(403).json({ error: "User account is inactive" });
    }

    let isMatch = false;
    if (dbUser.password_hash) {
      isMatch = await bcrypt.compare(password, dbUser.password_hash);
    }

    // Allow demo password ONLY for the 4 explicit demo accounts when DEMO_MODE=true
    if (!isMatch && demoUser && password === "password123") {
      isMatch = true;
    }

    if (!isMatch) {
      return res.status(401).json({ error: "Invalid credentials" });
    }

    const resp = buildTokenResponse(dbUser);

    await pool
      .query(
        "UPDATE employees SET refresh_token = $1, updated_at = NOW() WHERE employee_id = $2",
        [resp.refreshToken, dbUser.employee_id]
      )
      .catch((err) =>
        console.warn("[Auth] Could not persist refresh token:", err.message)
      );

    return res.json(resp);
  } catch (error) {
    console.error("[Auth] Login error:", error.message);
    return res.status(500).json({ error: "Authentication failed" });
  }
};

// ------------------------------------
// Refresh Token Controller
// ------------------------------------
export const refreshToken = async (req, res) => {
  try {
    const { refreshToken: tokenInput } = req.body || {};
    if (!tokenInput || typeof tokenInput !== "string") {
      return res.status(401).json({ error: "Refresh token required" });
    }

    const { jwtRefreshSecret } = getJwtSecrets();
    let decoded;
    try {
      decoded = jwt.verify(tokenInput, jwtRefreshSecret);
    } catch {
      return res.status(403).json({ error: "Invalid or expired refresh token" });
    }

    if (!decoded || !decoded.id) {
      return res.status(403).json({ error: "Invalid refresh token payload" });
    }

    let user = null;
    let dbUnavailable = isDbCoolingDown();

    if (!dbUnavailable) {
      try {
        const query = `
          SELECT
            e.employee_id,
            e.employee_code,
            e.first_name,
            e.last_name,
            e.email,
            e.refresh_token,
            e.role AS role_id,
            ur.name AS role_name,
            e.department AS department_id,
            d.name AS department_name,
            e.designation,
            e.is_active
          FROM employees e
          LEFT JOIN user_roles ur ON ur.id = e.role
          LEFT JOIN departments d ON d.id = e.department
          WHERE e.employee_id = $1
        `;
        const result = await pool.query(query, [decoded.id]);
        markDbSuccess();
        user = result.rows[0] || null;
      } catch (err) {
        markDbFailure(err);
        dbUnavailable = true;
        console.warn("[Auth] Refresh token DB lookup error:", err.message);
      }
    }

    if (dbUnavailable) {
      const demoUser = isDemoMode()
        ? DEMO_USERS[String(decoded.email || "").toLowerCase()]
        : null;
      if (demoUser && demoUser.employee_id === decoded.id) {
        const resp = buildTokenResponse(demoUser);
        return res.json({
          accessToken: resp.accessToken,
          refreshToken: resp.refreshToken,
        });
      }
      return res.status(503).json({ error: "Authentication service unavailable" });
    }

    if (!user || !user.is_active) {
      return res.status(403).json({ error: "Account not found or inactive" });
    }

    // Verify stored refresh token matches (blocks logged-out or rotated tokens)
    if (user.refresh_token !== tokenInput) {
      const demoBypass =
        isDemoMode() &&
        DEMO_USERS[String(user.email || "").toLowerCase()] &&
        !user.refresh_token;
      if (!demoBypass) {
        return res.status(403).json({ error: "Refresh token has been revoked" });
      }
    }

    const resp = buildTokenResponse(user);

    await pool
      .query(
        "UPDATE employees SET refresh_token = $1, updated_at = NOW() WHERE employee_id = $2",
        [resp.refreshToken, user.employee_id]
      )
      .catch((err) =>
        console.warn("[Auth] Could not rotate refresh token:", err.message)
      );

    return res.json({
      accessToken: resp.accessToken,
      refreshToken: resp.refreshToken,
    });
  } catch (error) {
    console.error("[Auth] Refresh token error:", error.message);
    return res.status(403).json({ error: "Invalid refresh token" });
  }
};

// ------------------------------------
// Logout Controller
// ------------------------------------
export const logout = async (req, res) => {
  try {
    const userId = req.user?.id;
    if (userId && !isDbCoolingDown()) {
      await pool
        .query(
          "UPDATE employees SET refresh_token = NULL, updated_at = NOW() WHERE employee_id = $1",
          [userId]
        )
        .catch(() => {});
    }
    return res.json({ message: "Logout successful" });
  } catch (error) {
    console.error("Logout error:", error.message);
    return res.json({ message: "Logout successful" });
  }
};

// ------------------------------------
// Change Password Controller
// ------------------------------------
export const changePassword = async (req, res) => {
  try {
    const userId = req.user.id;
    const { currentPassword, newPassword } = req.body || {};

    if (!currentPassword || !newPassword) {
      return res.status(400).json({
        error: "Current and new password are required",
      });
    }

    if (String(newPassword).length < 8) {
      return res.status(400).json({
        error: "Password must be at least 8 characters long",
      });
    }

    const result = await pool.query(
      "SELECT password_hash FROM employees WHERE employee_id = $1 AND is_active = TRUE",
      [userId]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: "Active account not found" });
    }

    const user = result.rows[0];
    const isValid = await bcrypt.compare(currentPassword, user.password_hash);
    if (!isValid) {
      return res.status(401).json({ error: "Current password is incorrect" });
    }

    const hashedPassword = await bcrypt.hash(newPassword, 10);
    await pool.query(
      "UPDATE employees SET password_hash = $1, refresh_token = NULL, updated_at = NOW() WHERE employee_id = $2",
      [hashedPassword, userId]
    );

    return res.json({ message: "Password changed successfully" });
  } catch (error) {
    console.error("[Auth] Change password failed:", error.message);
    return res.status(500).json({ error: "Failed to change password" });
  }
};

// ------------------------------------
// Get Current User
// ------------------------------------
export const getCurrentUser = async (req, res) => {
  try {
    const userId = req.user.id;
    let user = null;
    let dbUnavailable = isDbCoolingDown();

    if (!dbUnavailable) {
      try {
        const query = `
          SELECT
            e.employee_id,
            e.employee_code,
            e.first_name,
            e.last_name,
            e.email,
            e.role AS role_id,
            ur.name AS role_name,
            e.department AS department_id,
            d.name AS department_name,
            e.designation
          FROM employees e
          LEFT JOIN user_roles ur ON ur.id = e.role
          LEFT JOIN departments d ON d.id = e.department
          WHERE e.employee_id = $1 AND e.is_active = TRUE
        `;
        const result = await pool.query(query, [userId]);
        markDbSuccess();
        user = result.rows[0] || null;
      } catch (err) {
        markDbFailure(err);
        dbUnavailable = true;
        console.warn("[Auth] getCurrentUser DB query failed:", err.message);
      }
    }

    if (dbUnavailable) {
      const demoUser = isDemoMode()
        ? DEMO_USERS[String(req.user.email || "").toLowerCase()]
        : null;
      if (demoUser && demoUser.employee_id === userId) {
        return res.json(buildTokenResponse(demoUser).user);
      }
      return res.status(503).json({ error: "Service temporarily unavailable" });
    }

    if (!user) {
      return res.status(401).json({ error: "User account not found or inactive" });
    }

    return res.json({
      id: user.employee_id,
      employeeCode: user.employee_code,
      name: `${user.first_name} ${user.last_name}`.trim(),
      first_name: user.first_name,
      last_name: user.last_name,
      email: user.email,
      role: user.role_name,
      roleId: user.role_id,
      department: user.department_name,
      departmentId: user.department_id,
      designation: user.designation,
    });
  } catch (error) {
    console.error("[Auth] getCurrentUser error:", error.message);
    return res.status(500).json({ error: "Failed to load current user" });
  }
};
