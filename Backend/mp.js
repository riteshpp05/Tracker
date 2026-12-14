import pool from "./src/config/database.js";
import bcrypt from "bcryptjs";

const migratePasswords = async () => {
  try {
    const res = await pool.query("SELECT employee_id, password_hash FROM employees");
    for (const user of res.rows) {
      const plainPassword = user.password_hash;
      if (!plainPassword) continue;
      if (plainPassword.startsWith("$2a$") || plainPassword.startsWith("$2b$") || plainPassword.startsWith("$2y$")) {
        continue;
      }
      const hashedPassword = await bcrypt.hash(plainPassword, 10);
      await pool.query("UPDATE employees SET password_hash = $1 WHERE employee_id = $2", [
        hashedPassword,
        user.employee_id,
      ]);
      console.log(`Updated password for user: ${user.employee_id}`);
    }
    console.log("Migration complete.");
  } catch (err) {
    console.error("Migration error:", err.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
};

migratePasswords();
