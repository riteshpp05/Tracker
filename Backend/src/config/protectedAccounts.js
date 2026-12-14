/**
 * Protected Admin Configuration
 * Super admin that cannot be deleted, deactivated, or demoted
 */

export const PROTECTED_ADMIN_EMAIL =
  process.env.PROTECTED_ADMIN_EMAIL || "admin@shendeindustries.com";
export const PROTECTED_ADMIN_ID =
  process.env.PROTECTED_ADMIN_ID || "e0000000-0000-0000-0000-000000000001";
export const PROTECTED_ADMIN_CODE =
  process.env.PROTECTED_ADMIN_CODE || "SH-001";
