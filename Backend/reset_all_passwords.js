import bcrypt from "bcryptjs";
import pool from "./src/config/database.js";

async function resetAllPasswords() {
  const newPassword = process.argv[2] || process.env.RESET_ALL_PASSWORD;
  if (process.env.ALLOW_BULK_PASSWORD_RESET !== "true" || !newPassword || newPassword.length < 8) {
    console.error(
      "Refusing bulk password reset. Set ALLOW_BULK_PASSWORD_RESET=true and pass a >=8 char password."
    );
    process.exit(1);
  }

  try {
    const hash = await bcrypt.hash(newPassword, 10);
    const res = await pool.query("UPDATE employees SET password_hash = $1, refresh_token = NULL", [hash]);
    console.log(`Updated password hash for ${res.rowCount} employees.`);
  } catch (err) {
    console.error("Error resetting passwords:", err.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
}

resetAllPasswords();
