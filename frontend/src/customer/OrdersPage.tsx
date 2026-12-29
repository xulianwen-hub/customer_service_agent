import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  getAppConfig,
  listOrders,
  loadDemoOrders,
  type OrderSummary,
} from "./customerApi";
import { formatDateTime, orderStatusLabel } from "./format";

export function OrdersPage() {
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [demoMode, setDemoMode] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);

  async function loadOrders() {
    setLoading(true);
    setError(null);
    try {
      setOrders(await listOrders());
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载订单，请稍后重试。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadOrders();
    void getAppConfig()
      .then((config) => setDemoMode(config.demo_mode))
      .catch(() => setDemoMode(false));
  }, []);

  async function provisionDemoOrders() {
    if (demoBusy) {
      return;
    }
    setDemoBusy(true);
    setError(null);
    try {
      setOrders(await loadDemoOrders());
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "无法载入演示订单，请稍后重试。",
      );
    } finally {
      setDemoBusy(false);
    }
  }

  return (
    <section className="customer-page">
      <header className="customer-page-head">
        <div>
          <span className="customer-kicker">ORDER CENTER</span>
          <h1>我的订单</h1>
          <p>这里只显示当前登录账号的订单，进入详情可以查看商品、价格和物流状态。</p>
        </div>
        <span className="customer-count-pill">{orders.length} 笔订单</span>
      </header>

      {error && (
        <div className="customer-alert error" role="alert">
          <span>{error}</span>
          <button onClick={() => void loadOrders()} type="button">
            重试
          </button>
        </div>
      )}

      {loading ? (
        <div className="customer-state">正在加载订单…</div>
      ) : orders.length === 0 ? (
        <div className="customer-empty">
          <span className="customer-empty-mark">订单</span>
          <h2>还没有订单</h2>
          <p>正常注册的新账号不会自动拥有订单，订单由商城交易产生。</p>
          {demoMode && (
            <button
              className="button primary"
              disabled={demoBusy}
              onClick={() => void provisionDemoOrders()}
              type="button"
            >
              {demoBusy ? "正在生成…" : "载入演示订单"}
            </button>
          )}
        </div>
      ) : (
        <div className="order-grid">
          {orders.map((order) => (
            <article className="order-card" key={order.order_id}>
              <div className="order-card-head">
                <div>
                  <span className="order-label">订单号</span>
                  <strong>{order.order_id}</strong>
                </div>
                <span
                  className={`status-pill status-${order.status.toLowerCase()}`}
                >
                  {orderStatusLabel(order.status)}
                </span>
              </div>
              <div className="order-card-meta">
                下单时间 {formatDateTime(order.ordered_at)}
              </div>
              <div className="order-card-items">
                {order.items.map((item) => (
                  <div key={item.order_item_id}>
                    <span>{item.product_name}</span>
                    <strong>× {item.quantity}</strong>
                  </div>
                ))}
              </div>
              <div className="order-card-footer">
                <span>共 {order.total_quantity} 件商品</span>
                <Link to={`/orders/${encodeURIComponent(order.order_id)}`}>
                  查看详情 <span aria-hidden="true">→</span>
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
