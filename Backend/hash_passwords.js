import pool from "./src/config/database.js";
import bcrypt from "bcryptjs";

async function hashPasswords() {
  try {
    const users = await pool.query("SELECT employee_id, password_hash FROM employees");
    for (const user of users.rows) {
      const current = user.password_hash || "";
      if (!current || current.startsWith("$2a$") || current.startsWith("$2b$") || current.startsWith("$2y$")) {
        continue;
      }
      const hashed = await bcrypt.hash(current, 10);
      await pool.query("UPDATE employees SET password_hash = $1 WHERE employee_id = $2", [
        hashed,
        user.employee_id,
      ]);
      console.log(`Hashed password for user ${user.employee_id}`);
    }
    console.log("All plaintext passwords hashed.");
  } finally {
    await pool.end();
  }
}

hashPasswords();
