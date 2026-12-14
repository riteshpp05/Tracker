import bcrypt from "bcryptjs";
import pool from "./src/config/database.js";

async function resetAdminPassword() {
  const targetEmail = process.argv[2] || process.env.RESET_ADMIN_EMAIL;
  const newPassword = process.argv[3] || process.env.RESET_ADMIN_PASSWORD;

  if (!targetEmail || !newPassword || newPassword.length < 8) {
    console.error("Usage: node reset_admin.js <email> <newPassword(min 8 chars)>");
    process.exit(1);
  }

  try {
    const hash = await bcrypt.hash(newPassword, 10);
    const result = await pool.query(
      "UPDATE employees SET password_hash = $1, refresh_token = NULL WHERE LOWER(email) = LOWER($2) RETURNING employee_id",
      [hash, targetEmail]
    );
    if (result.rowCount === 0) {
      console.error(`No employee found for ${targetEmail}`);
      process.exitCode = 1;
    } else {
      console.log(`Password reset successfully for ${targetEmail}`);
    }
  } catch (err) {
    console.error("Error resetting password:", err.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
}

resetAdminPassword();
