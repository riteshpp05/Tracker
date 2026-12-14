import pool from '../config/database.js';

const notifications = {
  createNotification: async ({ employeeId, type, title, message, link }) => {
    try {
      const result = await pool.query(
        `INSERT INTO notifications (recipient_id, type, title, message, link, is_read, created_at)
         VALUES ($1, $2, $3, $4, $5, FALSE, NOW())
         RETURNING *`,
        [employeeId, type, title, message, link || null]
      );
      return result.rows[0];
    } catch (error) {
      console.error('Create notification error:', error);
      throw error;
    }
  },

  notifyTimesheetSubmitted: async (employeeId, managerId, timesheetId) => {
    const employee = await pool.query(
      'SELECT first_name, last_name FROM employees WHERE employee_id = $1',
      [employeeId]
    );
    const emp = employee.rows[0] || { first_name: 'Employee', last_name: '' };

    await notifications.createNotification({
      employeeId: managerId,
      type: 'TIMESHEET_SUBMITTED',
      title: 'New Timesheet Submission',
      message: `${emp.first_name} ${emp.last_name} has submitted a timesheet for review.`,
      link: `/manager/timesheets/${timesheetId}`,
    });
  },

  notifyTimesheetApproved: async (employeeId, timesheetId) => {
    await notifications.createNotification({
      employeeId,
      type: 'TIMESHEET_APPROVED',
      title: 'Timesheet Approved',
      message: 'Your timesheet has been approved.',
      link: `/employee/timesheets/${timesheetId}`,
    });
  },

  notifyTimesheetRejected: async (employeeId, timesheetId, comments) => {
    await notifications.createNotification({
      employeeId,
      type: 'TIMESHEET_REJECTED',
      title: 'Timesheet Rejected',
      message: `Your timesheet was rejected. ${comments ? `Reason: ${comments}` : ''}`,
      link: `/employee/timesheets/${timesheetId}`,
    });
  },

  notifyProjectAssigned: async (employeeId, projectId, projectName) => {
    await notifications.createNotification({
      employeeId,
      type: 'PROJECT_ASSIGNED',
      title: 'Project Assigned',
      message: `You have been assigned to project: ${projectName}`,
      link: `/projects/${projectId}`,
    });
  },

  sendTimesheetReminder: async () => {
    try {
      const weekDates = notifications.getWeekDates();
      const missingRes = await pool.query(
        `SELECT e.employee_id
         FROM employees e
         WHERE e.is_active = TRUE
           AND NOT EXISTS (
             SELECT 1
             FROM daily_timesheet_entries dte
             JOIN timesheet_status ts ON ts.id = dte.status
             WHERE dte.employee_id = e.employee_id
               AND dte.entry_date BETWEEN $1 AND $2
               AND LOWER(ts.name) IN ('submitted', 'approved', 'manager_approved', 'admin_approved', 'locked')
           )`,
        [weekDates.start, weekDates.end]
      );

      for (const emp of missingRes.rows) {
        await notifications.createNotification({
          employeeId: emp.employee_id,
          type: 'REMINDER',
          title: 'Timesheet Reminder',
          message: 'Please submit your timesheet entries for this week.',
          link: '/employee/timesheets',
        });
      }
    } catch (error) {
      console.error('Send reminder error:', error);
    }
  },

  getWeekDates: () => {
    const now = new Date();
    const day = now.getDay();
    const monday = new Date(now);
    monday.setDate(now.getDate() - day + (day === 0 ? -6 : 1));
    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);

    return {
      start: monday.toISOString().split('T')[0],
      end: sunday.toISOString().split('T')[0],
    };
  },
};

export default notifications;
