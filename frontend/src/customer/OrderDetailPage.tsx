import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  getOrder,
  getOrderLogistics,
  type LogisticsDetail,
  type OrderDetail,
  type OrderItem,
} from "./customerApi";
import {
  formatDateTime,
  formatMoney,
  logisticsStatusLabel,
  orderStatusLabel,
} from "./format";

function canRequestReturn(order: OrderDetail, item: OrderItem): boolean {
  return (
    ["DELIVERED", "COMPLETED"].includes(order.status) &&
    item.quantity > item.returned_quantity
  );
}

export function OrderDetailPage() {
  const { orderId = "" } = useParams<{ orderId: string }>();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [logistics, setLogistics] = useState<LogisticsDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    if (!orderId) {
      setError("订单号缺失。");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [nextOrder, nextLogistics] = await Promise.all([
        getOrder(orderId),
        getOrderLogistics(orderId),
      ]);
      setOrder(nextOrder);
      setLogistics(nextLogistics);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载订单详情。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [orderId]);

  return (
    <section className="customer-page">
      <Link className="customer-back-link" to="/orders">
        ← 返回订单列表
      </Link>

      {error && (
        <div className="customer-alert error" role="alert">
          <span>{error}</span>
          <button onClick={() => void load()} type="button">
            重试
          </button>
        </div>
      )}

      {loading ? (
        <div className="customer-state">正在加载订单详情…</div>
      ) : !order ? (
        <div className="customer-empty">
          <h2>找不到这张订单</h2>
          <p>订单不存在，或者不属于当前登录账号。</p>
        </div>
      ) : (
        <>
          <header className="customer-page-head">
            <div>
              <span className="customer-kicker">ORDER DETAIL</span>
              <h1>订单 {order.order_id}</h1>
              <p>订单状态与商品信息来自当前账号的订单数据。</p>
            </div>
            <span
              className={`status-pill status-${order.status.toLowerCase()}`}
            >
              {orderStatusLabel(order.status)}
            </span>
          </header>

          <div className="detail-grid">
            <section className="customer-panel">
              <div className="panel-heading">
                <h2>订单信息</h2>
                <span className="panel-code">ORDER</span>
              </div>
              <dl className="order-facts">
                <div>
                  <dt>下单时间</dt>
                  <dd>{formatDateTime(order.ordered_at)}</dd>
                </div>
                <div>
                  <dt>付款时间</dt>
                  <dd>{formatDateTime(order.paid_at)}</dd>
                </div>
                <div>
                  <dt>发货时间</dt>
                  <dd>{formatDateTime(order.shipped_at)}</dd>
                </div>
                <div>
                  <dt>签收时间</dt>
                  <dd>{formatDateTime(order.delivered_at)}</dd>
                </div>
              </dl>
            </section>

            <section className="customer-panel">
              <div className="panel-heading">
                <h2>订单金额</h2>
                <span className="panel-code">AMOUNT</span>
              </div>
              <div className="order-total">
                {formatMoney(
                  order.items.reduce(
                    (total, item) =>
                      total + item.unit_price_cents * item.quantity,
                    0,
                  ),
                )}
              </div>
              <p className="customer-note">以订单商品明细计算，不代表退款金额。</p>
            </section>
          </div>

          <section className="customer-panel">
            <div className="panel-heading">
              <h2>商品明细</h2>
              <span className="panel-code">ITEMS</span>
            </div>
            <div className="order-item-list">
              {order.items.map((item) => (
                <div className="order-item-row" key={item.order_item_id}>
                  <div className="order-item-copy">
                    <strong>{item.product_name}</strong>
                    <span>
                      商品编号 {item.order_item_id} · 数量 {item.quantity}
                    </span>
                  </div>
                  <div className="order-item-price">
                    {formatMoney(item.unit_price_cents)}
                  </div>
                  <div className="order-item-action">
                    {canRequestReturn(order, item) ? (
                      <Link
                        className="button"
                        to={`/orders/${encodeURIComponent(order.order_id)}/return?item=${encodeURIComponent(item.order_item_id)}`}
                      >
                        申请退货
                      </Link>
                    ) : (
                      <span className="customer-muted">
                        {item.quantity <= item.returned_quantity
                          ? "已全部申请"
                          : "当前订单状态不可申请"}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="customer-panel">
            <div className="panel-heading">
              <h2>物流进度</h2>
              <span className="panel-code">TRACKING</span>
            </div>
            {logistics && logistics.events.length > 0 ? (
              <div className="timeline">
                {logistics.events.map((event, index) => (
                  <div className="timeline-row" key={`${event.occurred_at}-${index}`}>
                    <span className="timeline-dot" />
                    <time>{formatDateTime(event.occurred_at)}</time>
                    <div>
                      <strong>{logisticsStatusLabel(event.status)}</strong>
                      <p>{event.description}</p>
                      <small>{event.location}</small>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="customer-muted">该订单暂时没有物流记录。</p>
            )}
          </section>
        </>
      )}
    </section>
  );
}
