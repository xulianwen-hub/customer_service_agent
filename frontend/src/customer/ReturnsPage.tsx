import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { listReturns, type ReturnTicketSummary } from "./customerApi";
import { formatDateTime } from "./format";

export function ReturnsPage() {
  const [tickets, setTickets] = useState<ReturnTicketSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setTickets(await listReturns());
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载退货申请。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <section className="customer-page">
      <header className="customer-page-head">
        <div>
          <span className="customer-kicker">AFTER-SALES</span>
          <h1>退货申请</h1>
          <p>提交后的退货工单都会保留在这里，可查看审核、寄回和退款进度。</p>
        </div>
        <span className="customer-count-pill">{tickets.length} 张工单</span>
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
        <div className="customer-state">正在加载退货申请…</div>
      ) : tickets.length === 0 ? (
        <div className="customer-empty">
          <span className="customer-empty-mark">退货</span>
          <h2>还没有退货申请</h2>
          <p>可以在订单详情中打开一笔订单，再选择商品申请退货。</p>
          <Link className="button" to="/orders">
            去我的订单
          </Link>
        </div>
      ) : (
        <div className="return-list">
          {tickets.map((ticket) => (
            <article className="return-card" key={ticket.ticket_no}>
              <div className="return-card-head">
                <div>
                  <span className="order-label">退货工单</span>
                  <strong>{ticket.ticket_no}</strong>
                </div>
                <span
                  className={`status-pill status-${ticket.status.toLowerCase()}`}
                >
                  {ticket.status_label}
                </span>
              </div>
              <div className="return-card-body">
                <div>
                  <span className="order-label">商品</span>
                  <span>
                    {ticket.product_name} × {ticket.quantity}
                  </span>
                </div>
                <div>
                  <span className="order-label">订单号</span>
                  <span>{ticket.order_id}</span>
                </div>
                <div>
                  <span className="order-label">下一步</span>
                  <span>{ticket.next_action}</span>
                </div>
              </div>
              <div className="order-card-footer">
                <span>{formatDateTime(ticket.updated_at)}</span>
                <Link
                  to={`/returns/${encodeURIComponent(ticket.ticket_no)}`}
                >
                  查看进度 <span aria-hidden="true">→</span>
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
