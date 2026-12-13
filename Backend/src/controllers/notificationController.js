import pool, {
  isDbCoolingDown,
  markDbFailure,
  markDbSuccess,
} from '../config/database.js';
import notificationService from '../services/notificationService.js';

// In-memory demo fallback store so notifications work smoothly when DB is offline/sleeping
const fallbackStore = new Map();

function getFallbackList(employeeId) {
  const key = String(employeeId || 'demo-user');
  if (!fallbackStore.has(key)) {
    const now = Date.now();
    fallbackStore.set(key, [
      {
        id: 'notif-demo-1',
        recipient_id: key,
        type: 'PAYROLL',
        title: 'Payroll Compliance Engine Active',
        message: 'Indian statutory PF, ESIC, PT, and TDS rules are ready for monthly processing.',
        link: '/admin/payroll/process',
        is_read: false,
        created_at: new Date(now - 15 * 60 * 1000).toISOString(),
      },
      {
        id: 'notif-demo-2',
        recipient_id: key,
        type: 'PORTAL',
        title: 'Location Policy Simulator Available',
        message: 'Test Net-to-CTC and CTC-to-Net salary waterfalls under Payroll > Location Policies.',
        link: '/admin/payroll/locations',
        is_read: false,
        created_at: new Date(now - 90 * 60 * 1000).toISOString(),
      },
    ]);
  }
  return fallbackStore.get(key);
}

function filterFallbackNotifications(employeeId, isRead, limit) {
  let list = getFallbackList(employeeId);
  if (isRead !== undefined) {
    const target = isRead === 'true';
    list = list.filter((n) => Boolean(n.is_read) === target);
  }
  return list.slice(0, limit);
}

// Get user notifications
export const getNotifications = async (req, res) => {
  const employeeId = req.user.id || req.user.employeeId;
  const { isRead, limit = 20 } = req.query;
  const parsedLimit = Math.max(1, parseInt(limit, 10) || 20);

  if (isDbCoolingDown()) {
    const notifications = filterFallbackNotifications(employeeId, isRead, parsedLimit);
    return res.json({ notifications, count: notifications.length, fallback: true });
  }

  try {
    let query = `
      SELECT * FROM notifications
      WHERE recipient_id = $1
    `;
    const params = [employeeId];

    if (isRead !== undefined) {
      params.push(isRead === 'true');
      query += ` AND is_read = $${params.length}`;
    }

    query += ' ORDER BY created_at DESC';

    params.push(parsedLimit);
    query += ` LIMIT $${params.length}`;

    const result = await pool.query(query, params);
    markDbSuccess();

    res.json({
      notifications: result.rows,
      count: result.rows.length,
    });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] getNotifications fallback:', error.message);
    const notifications = filterFallbackNotifications(employeeId, isRead, parsedLimit);
    res.json({ notifications, count: notifications.length, fallback: true });
  }
};

// Mark a single notification as read
export const markAsRead = async (req, res) => {
  const { id } = req.params;
  const employeeId = req.user.id || req.user.employeeId;

  const markFallback = () => {
    const list = getFallbackList(employeeId);
    const target = list.find((n) => String(n.id) === String(id));
    if (!target) return res.status(404).json({ error: 'Notification not found' });
    target.is_read = true;
    return res.json({ message: 'Notification marked as read', notification: target, fallback: true });
  };

  if (isDbCoolingDown()) return markFallback();

  try {
    const result = await pool.query(
      `UPDATE notifications
       SET is_read = TRUE
       WHERE id = $1 AND recipient_id = $2
       RETURNING *`,
      [id, employeeId]
    );
    markDbSuccess();

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'Notification not found' });
    }

    res.json({
      message: 'Notification marked as read',
      notification: result.rows[0],
    });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] markAsRead fallback:', error.message);
    markFallback();
  }
};

// Mark all notifications as read
export const markAllAsRead = async (req, res) => {
  const employeeId = req.user.id || req.user.employeeId;

  const markAllFallback = () => {
    getFallbackList(employeeId).forEach((n) => {
      n.is_read = true;
    });
    return res.json({ message: 'All notifications marked as read', fallback: true });
  };

  if (isDbCoolingDown()) return markAllFallback();

  try {
    await pool.query(
      `UPDATE notifications
       SET is_read = TRUE
       WHERE recipient_id = $1 AND is_read = FALSE`,
      [employeeId]
    );
    markDbSuccess();

    res.json({ message: 'All notifications marked as read' });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] markAllAsRead fallback:', error.message);
    markAllFallback();
  }
};

// Delete a notification
export const deleteNotification = async (req, res) => {
  const { id } = req.params;
  const employeeId = req.user.id || req.user.employeeId;

  const deleteFallback = () => {
    const list = getFallbackList(employeeId);
    const idx = list.findIndex((n) => String(n.id) === String(id));
    if (idx === -1) return res.status(404).json({ error: 'Notification not found' });
    list.splice(idx, 1);
    return res.json({ message: 'Notification deleted successfully', fallback: true });
  };

  if (isDbCoolingDown()) return deleteFallback();

  try {
    const result = await pool.query(
      'DELETE FROM notifications WHERE id = $1 AND recipient_id = $2 RETURNING *',
      [id, employeeId]
    );
    markDbSuccess();

    if (result.rows.length === 0) {
      return res.status(404).json({ error: 'Notification not found' });
    }

    res.json({ message: 'Notification deleted successfully' });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] deleteNotification fallback:', error.message);
    deleteFallback();
  }
};

// Send notification (Admin only via route guard)
export const sendNotification = async (req, res) => {
  const { employeeId, type, title, message, link } = req.body;

  if (!employeeId || !type || !title || !message) {
    return res.status(400).json({ error: 'All fields are required' });
  }

  const sendFallback = () => {
    const notif = {
      id: `notif-demo-${Date.now()}`,
      recipient_id: String(employeeId),
      type,
      title,
      message,
      link: link || null,
      is_read: false,
      created_at: new Date().toISOString(),
    };
    getFallbackList(employeeId).unshift(notif);
    return res.json({ message: 'Notification sent successfully', notification: notif, fallback: true });
  };

  if (isDbCoolingDown()) return sendFallback();

  try {
    const notif = await notificationService.createNotification({
      employeeId,
      type,
      title,
      message,
      link,
    });
    markDbSuccess();

    res.json({ message: 'Notification sent successfully', notification: notif });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] sendNotification fallback:', error.message);
    sendFallback();
  }
};

// Get unread count
export const getUnreadCount = async (req, res) => {
  const employeeId = req.user.id || req.user.employeeId;

  const unreadFallback = () => {
    const unread = getFallbackList(employeeId).filter((n) => !n.is_read).length;
    return res.json({ count: unread, fallback: true });
  };

  if (isDbCoolingDown()) return unreadFallback();

  try {
    const result = await pool.query(
      'SELECT COUNT(*) FROM notifications WHERE recipient_id = $1 AND is_read = FALSE',
      [employeeId]
    );
    markDbSuccess();

    res.json({ count: parseInt(result.rows[0].count, 10) });
  } catch (error) {
    markDbFailure(error);
    console.warn('[Notifications] getUnreadCount fallback:', error.message);
    unreadFallback();
  }
};

export default {
  getNotifications,
  markAsRead,
  markAllAsRead,
  deleteNotification,
  sendNotification,
  getUnreadCount,
};
