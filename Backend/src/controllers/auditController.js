import pool from '../config/database.js';

// Get audit logs with filters and pagination
export const getAuditLogs = async (req, res) => {
  try {
    const { startDate, endDate, action, actorId } = req.query;
    const limit = Math.min(Math.max(1, parseInt(req.query.limit, 10) || 100), 500);
    const offset = Math.max(0, parseInt(req.query.offset, 10) || 0);

    let whereClause = " WHERE 1=1";
    const filterParams = [];

    if (startDate) {
      filterParams.push(startDate);
      whereClause += ` AND al.created_at >= $${filterParams.length}`;
    }
    if (endDate) {
      filterParams.push(endDate);
      whereClause += ` AND al.created_at <= $${filterParams.length}`;
    }
    if (action) {
      filterParams.push(action);
      whereClause += ` AND al.action = $${filterParams.length}`;
    }
    if (actorId) {
      filterParams.push(actorId);
      whereClause += ` AND al.actor_id = $${filterParams.length}`;
    }

    const queryParams = [...filterParams, limit, offset];
    const query = `
      SELECT 
        al.id,
        al.actor_id,
        COALESCE(al.actor_name, e.first_name || ' ' || e.last_name, 'System') AS actor_name,
        COALESCE(al.actor_name, e.first_name || ' ' || e.last_name, 'System') AS employee_name,
        al.action,
        al.entity_type,
        al.entity_id,
        al.changes,
        al.ip_address,
        al.created_at
      FROM audit_logs al
      LEFT JOIN employees e ON al.actor_id = e.employee_id
      ${whereClause}
      ORDER BY al.created_at DESC
      LIMIT $${filterParams.length + 1} OFFSET $${filterParams.length + 2}
    `;

    const [result, countResult] = await Promise.all([
      pool.query(query, queryParams),
      pool.query(`SELECT COUNT(*) FROM audit_logs al ${whereClause}`, filterParams),
    ]);

    res.json({
      logs: result.rows,
      total: parseInt(countResult.rows[0].count, 10),
      limit,
      offset,
    });
  } catch (error) {
    console.error('Get audit logs error:', error);
    res.status(500).json({ error: 'Failed to fetch audit logs' });
  }
};

// Get audit log by ID
export const getAuditLogById = async (req, res) => {
  try {
    const { id } = req.params;

    const result = await pool.query(
      `SELECT 
        al.id,
        al.actor_id,
        COALESCE(al.actor_name, e.first_name || ' ' || e.last_name, 'System') AS actor_name,
        al.action,
        al.entity_type,
        al.entity_id,
        al.changes,
        al.ip_address,
        al.created_at
       FROM audit_logs al
       LEFT JOIN employees e ON al.actor_id = e.employee_id
       WHERE al.id = $1`,
      [id]
    );

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'Audit log not found' });
    }

    res.json(result.rows[0]);
  } catch (error) {
    console.error('Get audit log error:', error);
    res.status(500).json({ error: 'Failed to fetch audit log' });
  }
};

// Export audit logs (filtered dataset)
export const exportAuditLogs = async (req, res) => {
  try {
    const { startDate, endDate, action } = req.query;

    let query = `
      SELECT 
        al.id,
        al.actor_id,
        COALESCE(al.actor_name, e.first_name || ' ' || e.last_name, 'System') AS actor_name,
        al.action,
        al.entity_type,
        al.entity_id,
        al.ip_address,
        al.changes,
        al.created_at
      FROM audit_logs al
      LEFT JOIN employees e ON al.actor_id = e.employee_id
      WHERE 1=1
    `;
    const params = [];

    if (startDate) {
      params.push(startDate);
      query += ` AND al.created_at >= $${params.length}`;
    }
    if (endDate) {
      params.push(endDate);
      query += ` AND al.created_at <= $${params.length}`;
    }
    if (action) {
      params.push(action);
      query += ` AND al.action = $${params.length}`;
    }

    query += ' ORDER BY al.created_at DESC';
    const result = await pool.query(query, params);

    res.json({
      data: result.rows,
      count: result.rows.length,
    });
  } catch (error) {
    console.error('Export audit logs error:', error);
    res.status(500).json({ error: 'Failed to export audit logs' });
  }
};

