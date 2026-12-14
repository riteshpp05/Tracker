// Backend/src/config/auth.js

export const DEMO_USERS = {
  "admin@shendeindustries.com": {
    employee_id: "e0000000-0000-0000-0000-000000000001",
    employee_code: "SH-001",
    first_name: "Ritesh",
    last_name: "Shende",
    email: "admin@shendeindustries.com",
    role_id: 1,
    role_name: "ADMIN",
    department_id: 1,
    department_name: "Executive Management",
    designation: "Managing Director & CEO",
    is_active: true,
  },
  "hr@shendeindustries.com": {
    employee_id: "e0000000-0000-0000-0000-000000000002",
    employee_code: "SH-002",
    first_name: "Priya",
    last_name: "Deshmukh",
    email: "hr@shendeindustries.com",
    role_id: 2,
    role_name: "HR",
    department_id: 2,
    department_name: "Human Resources",
    designation: "Head of Human Resources",
    is_active: true,
  },
  "manager@shendeindustries.com": {
    employee_id: "e0000000-0000-0000-0000-000000000003",
    employee_code: "SH-003",
    first_name: "Suresh",
    last_name: "Kulkarni",
    email: "manager@shendeindustries.com",
    role_id: 3,
    role_name: "MANAGER",
    department_id: 3,
    department_name: "Industrial Automation",
    designation: "General Manager - Operations",
    is_active: true,
  },
  "employee@shendeindustries.com": {
    employee_id: "e0000000-0000-0000-0000-000000000004",
    employee_code: "SH-004",
    first_name: "Vikram",
    last_name: "Patil",
    email: "employee@shendeindustries.com",
    role_id: 4,
    role_name: "EMPLOYEE",
    department_id: 4,
    department_name: "Logistics & Delivery",
    designation: "Lead Automation Engineer",
    is_active: true,
  },
};

export const DEMO_USER_IDS = new Set(
  Object.values(DEMO_USERS).map((u) => u.employee_id)
);

export function isDemoMode() {
  return String(process.env.DEMO_MODE || "").trim().toLowerCase() === "true";
}

const DEV_JWT_FALLBACK = "shende_dev_only_jwt_secret_not_for_production";
const DEV_REFRESH_FALLBACK = "shende_dev_only_refresh_secret_not_for_production";

export function getJwtSecrets() {
  const envJwt = process.env.JWT_SECRET?.trim();
  const envRefresh = process.env.JWT_REFRESH_SECRET?.trim();
  const isProdStrict = process.env.NODE_ENV === "production" && !isDemoMode();

  if (isProdStrict) {
    if (!envJwt || !envRefresh) {
      throw new Error(
        "JWT_SECRET and JWT_REFRESH_SECRET must be set in production unless DEMO_MODE=true."
      );
    }
    if (envJwt === envRefresh) {
      throw new Error(
        "JWT_REFRESH_SECRET must be distinct from JWT_SECRET in production."
      );
    }
  }

  return {
    jwtSecret: envJwt || DEV_JWT_FALLBACK,
    jwtRefreshSecret:
      envRefresh || (envJwt ? `${envJwt}::refresh` : DEV_REFRESH_FALLBACK),
  };
}
