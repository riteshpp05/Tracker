import pool from "./src/config/database.js";

const checkUsers = async () => {
  try {
    const res = await pool.query(`
      SELECT 
        e.employee_id,
        e.employee_code,
        e.email,
        e.is_active,
        ur.name AS role_name
      FROM employees e
      LEFT JOIN user_roles ur ON e.role = ur.id
      ORDER BY e.employee_code ASC
    `);
    console.table(res.rows);
  } catch (error) {
    console.error("Error querying users:", error.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
};

checkUsers();
