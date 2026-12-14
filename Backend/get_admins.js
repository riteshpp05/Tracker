import pool from "./src/config/database.js";

async function findAdmins() {
  try {
    const res = await pool.query(`
      SELECT u.employee_id, u.employee_code, u.email, u.first_name, ur.name AS role
      FROM employees u
      JOIN user_roles ur ON u.role = ur.id
      WHERE ur.name = 'ADMIN'
    `);
    console.table(res.rows);
  } catch (err) {
    console.error("Error executing query:", err.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
}

findAdmins();
