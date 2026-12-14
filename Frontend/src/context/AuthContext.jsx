import React, { createContext, useContext, useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import authService from "../services/authService";
import { clearCache, setAuthToken } from "../services/api";
import { toast } from "sonner";

const TOKEN_KEYS = {
  access: "accessToken",
  refresh: "refreshToken",
  user: "currentUser",
};

// Export Context as a named export
export const AuthContext = createContext(undefined);

/**
 * Normalize user object from backend so that:
 * - user.role is always a string name ("ADMIN" / "MANAGER" / "EMPLOYEE")
 * - user.roleId keeps the numeric FK (if present)
 * - same for department / departmentId
 * - derived flags: isAdmin / isManager / isEmployee
 */
function normalizeUser(raw) {
  if (!raw) return null;

  // Try to detect fields the backend might be sending
  const roleName =
    raw.roleName ||
    raw.role_name ||
    (typeof raw.role === "string" ? raw.role : null);

  const roleId =
    raw.roleId ??
    raw.role_id ??
    (typeof raw.role === "number" ? raw.role : null);

  const departmentName =
    raw.departmentName ||
    raw.department_name ||
    (typeof raw.department === "string" ? raw.department : null);

  const departmentId =
    raw.departmentId ??
    raw.department_id ??
    (typeof raw.department === "number" ? raw.department : null);

  const normalizedRole = roleName ? String(roleName).toUpperCase() : null;
  const normalizedDept = departmentName
    ? String(departmentName).toUpperCase()
    : null;

  const isAdmin = normalizedRole === "ADMIN";
  const isHR = normalizedRole === "HR";
  const isManager = normalizedRole === "MANAGER";
  const isEmployee = normalizedRole === "EMPLOYEE";

  return {
    ...raw,
    role: normalizedRole,
    roleId,
    department: normalizedDept,
    departmentId,
    isAdmin,
    isHR,
    isManager,
    isEmployee,
  };
}

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const navigate = useNavigate(); // ← Added for logout navigation

  // Rehydrate from localStorage and verify active token against /auth/me
  useEffect(() => {
    let active = true;

    async function hydrateSession() {
      const accessToken = localStorage.getItem(TOKEN_KEYS.access);
      try {
        const raw = localStorage.getItem(TOKEN_KEYS.user) || localStorage.getItem("user");
        if (raw && accessToken) {
          const normalized = normalizeUser(JSON.parse(raw));
          if (active) setUser(normalized);
        }
      } catch (error) {
        if (import.meta.env.DEV) {
          console.warn("[Auth] Failed to parse stored session:", error);
        }
      }

      if (accessToken) {
        try {
          const verifiedUser = await authService.getCurrentSessionUser();
          if (active && verifiedUser) {
            const normalizedVerified = normalizeUser(verifiedUser);
            localStorage.setItem(TOKEN_KEYS.user, JSON.stringify(normalizedVerified));
            setUser(normalizedVerified);
          }
        } catch (err) {
          const status = err?.response?.status;
          if (active && (status === 401 || status === 403)) {
            localStorage.removeItem(TOKEN_KEYS.access);
            localStorage.removeItem(TOKEN_KEYS.refresh);
            localStorage.removeItem(TOKEN_KEYS.user);
            localStorage.removeItem("user");
            setAuthToken(null);
            setUser(null);
          }
        }
      } else if (active) {
        setUser(null);
      }

      if (active) setIsLoading(false);
    }

    hydrateSession();
    return () => {
      active = false;
    };
  }, []);

  const login = async (credentials) => {
    // Clear cache before login to ensure fresh state
    clearCache();

    const response = await authService.login(credentials);
    const { accessToken, refreshToken, user: loggedUser } = response || {};

    if (!accessToken || !refreshToken || !loggedUser) {
      throw new Error("Invalid login response: missing tokens or user");
    }

    const normalizedUser = normalizeUser(loggedUser);

    localStorage.setItem(TOKEN_KEYS.access, accessToken);
    localStorage.setItem(TOKEN_KEYS.refresh, refreshToken);
    localStorage.setItem(TOKEN_KEYS.user, JSON.stringify(normalizedUser));
    setAuthToken(accessToken);

    setUser(normalizedUser);
    return normalizedUser;
  };

  const logout = async () => {
    try {
      const rt = localStorage.getItem(TOKEN_KEYS.refresh) || undefined;
      await authService.logout(rt);
    } catch (e) {
      // Ignore network errors on logout
    } finally {
      // Clear all tokens and user data
      localStorage.removeItem(TOKEN_KEYS.access);
      localStorage.removeItem(TOKEN_KEYS.refresh);
      localStorage.removeItem(TOKEN_KEYS.user);
      localStorage.removeItem("user");
      setAuthToken(null);

      // Clear API Cache on Logout
      clearCache();

      setUser(null);
      navigate("/login", { replace: true });

      window.history.pushState(null, "", "/login");

      const blockBack = () => {
        window.history.pushState(null, "", "/login");
      };

      window.addEventListener("popstate", blockBack);
      setTimeout(() => {
        window.removeEventListener("popstate", blockBack);
      }, 100);

      toast.success("Logged out successfully");
    }
  };

  const value = {
    user,
    isAuthenticated: !!user,
    isLoading,
    login,
    logout,
    // Convenience accessors for role-based checks
    isAdmin: !!user?.isAdmin,
    isHR: !!user?.isHR,
    isManager: !!user?.isManager,
    isEmployee: !!user?.isEmployee,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
};

// Named exports only for reliable HMR support
