import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  listNotifications,
  markNotificationRead,
  type CustomerNotification,
} from "./customerApi";
import { formatDateTime } from "./format";

export function NotificationsPage() {
  const [notifications, setNotifications] = useState<CustomerNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [markingId, setMarkingId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const response = await listNotifications(false);
      setNotifications(response.notifications);
      setUnreadCount(response.unread_count);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载通知。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function markRead(notification: CustomerNotification) {
    if (notification.read_at) {
      return;
    }
    setMarkingId(notification.notification_id);
    try {
      const updated = await markNotificationRead(notification.notification_id);
      setNotifications((current) =>
        current.map((item) =>
          item.notification_id === updated.notification_id ? updated : item,
        ),
      );
      setUnreadCount((count) => Math.max(0, count - 1));
      window.dispatchEvent(new Event("shopcare:notifications-changed"));
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法标记为已读。",
      );
    } finally {
      setMarkingId(null);
    }
  }

  return (
    <section className="customer-page">
      <header className="customer-page-head">
        <div>
          <span className="customer-kicker">NOTIFICATIONS</span>
          <h1>通知中心</h1>
          <p>退货审核、退款结果和后续处理进展都会出现在这里。</p>
        </div>
        <span className="customer-count-pill">
          {unreadCount > 0 ? `${unreadCount} 条未读` : "全部已读"}
        </span>
      </header>

      {error && (
        <div className="customer-alert error" role="alert">
          <span>{error}</span>
          <button onClick={() => void load()} type="button">
            重试
          </button>
        </div>
      )}

      {loading ? (
        <div className="customer-state">正在加载通知…</div>
      ) : notifications.length === 0 ? (
        <div className="customer-empty">
          <span className="customer-empty-mark">通知</span>
          <h2>还没有通知</h2>
          <p>当退货申请有审核或退款结果时，会在这里提醒你。</p>
        </div>
      ) : (
        <div className="notification-list">
          {notifications.map((notification) => (
            <article
              className={`notification-card ${
                notification.read_at ? "read" : "unread"
              }`}
              key={notification.notification_id}
            >
              <div className="notification-head">
                <div>
                  <span className="notification-kicker">
                    {notification.notification_type}
                  </span>
                  <h2>{notification.title}</h2>
                </div>
                <time>{formatDateTime(notification.created_at)}</time>
              </div>
              <p>{notification.content}</p>
              <div className="notification-actions">
                {!notification.read_at && (
                  <button
                    className="button"
                    disabled={markingId === notification.notification_id}
                    onClick={() => void markRead(notification)}
                    type="button"
                  >
                    {markingId === notification.notification_id
                      ? "处理中…"
                      : "标为已读"}
                  </button>
                )}
                {notification.ticket_no && (
                  <Link
                    onClick={() => void markRead(notification)}
                    to={`/returns/${encodeURIComponent(notification.ticket_no)}`}
                  >
                    查看退货进度 →
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
