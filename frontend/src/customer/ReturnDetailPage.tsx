import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ConfirmDialog } from "./ConfirmDialog";
import {
  cancelReturn,
  CustomerApiError,
  getReturn,
  type ReturnTicketDetail,
} from "./customerApi";
import {
  formatDateTime,
  formatMoney,
  refundStatusLabel,
  shipmentStatusLabel,
} from "./format";

export function ReturnDetailPage() {
  const { ticketNo = "" } = useParams<{ ticketNo: string }>();
  const [detail, setDetail] = useState<ReturnTicketDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  async function load() {
    if (!ticketNo) {
      setError("退货工单号缺失。");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setDetail(await getReturn(ticketNo));
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载退货详情。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [ticketNo]);

  async function cancel() {
    if (!detail || cancelling) {
      return;
    }
    setCancelling(true);
    setError(null);
    try {
      setDetail(await cancelReturn(detail.ticket_no));
      setConfirmCancel(false);
    } catch (caught) {
      setConfirmCancel(false);
      setError(
        caught instanceof Error ? caught.message : "撤销申请失败。",
      );
      if (caught instanceof CustomerApiError) {
        try {
          setDetail(await getReturn(detail.ticket_no));
        } catch {
          // Keep the original action error visible; the page can be retried.
        }
      }
    } finally {
      setCancelling(false);
    }
  }

  return (
    <section className="customer-page">
      <Link className="customer-back-link" to="/returns">
        ← 返回退货列表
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
        <div className="customer-state">正在加载退货详情…</div>
      ) : !detail ? (
        <div className="customer-empty">
          <h2>找不到该退货申请</h2>
          <p>工单不存在，或者不属于当前登录账号。</p>
        </div>
      ) : (
        <>
          <header className="customer-page-head">
            <div>
              <span className="customer-kicker">RETURN DETAIL</span>
              <h1>退货工单 {detail.ticket_no}</h1>
              <p>
                订单 {detail.order_id} · {detail.product_name} ×{" "}
                {detail.quantity}
              </p>
            </div>
            <span
              className={`status-pill status-${detail.status.toLowerCase()}`}
            >
              {detail.status_label}
            </span>
          </header>

          <section className="customer-panel return-next-panel">
            <div>
              <span className="panel-code">NEXT STEP</span>
              <h2>{detail.next_action}</h2>
              <p>
                申请创建于 {formatDateTime(detail.created_at)}，最近更新于{" "}
                {formatDateTime(detail.updated_at)}。
              </p>
            </div>
            <div className="return-detail-actions">
              <Link
                className="button"
                to={`/orders/${encodeURIComponent(detail.order_id)}`}
              >
                查看原订单
              </Link>
              {detail.can_cancel && (
                <button
                  className="button"
                  onClick={() => setConfirmCancel(true)}
                  type="button"
                >
                  撤销申请
                </button>
              )}
            </div>
          </section>

          <div className="detail-grid">
            <section className="customer-panel">
              <div className="panel-heading">
                <h2>退款信息</h2>
                <span className="panel-code">REFUND</span>
              </div>
              {detail.refund ? (
                <dl className="order-facts">
                  <div>
                    <dt>金额</dt>
                    <dd>
                      {formatMoney(
                        detail.refund.amount_cents,
                        detail.refund.currency,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>状态</dt>
                    <dd>{refundStatusLabel(detail.refund.status)}</dd>
                  </div>
                  <div>
                    <dt>完成时间</dt>
                    <dd>{formatDateTime(detail.refund.completed_at)}</dd>
                  </div>
                  {detail.refund.failure_reason && (
                    <div>
                      <dt>异常原因</dt>
                      <dd>{detail.refund.failure_reason}</dd>
                    </div>
                  )}
                </dl>
              ) : (
                <p className="customer-muted">尚未产生退款记录。</p>
              )}
            </section>

            <section className="customer-panel">
              <div className="panel-heading">
                <h2>回寄物流</h2>
                <span className="panel-code">RETURN SHIPMENT</span>
              </div>
              {detail.shipment ? (
                <dl className="order-facts">
                  <div>
                    <dt>承运商</dt>
                    <dd>{detail.shipment.carrier}</dd>
                  </div>
                  <div>
                    <dt>运单号</dt>
                    <dd>{detail.shipment.tracking_no}</dd>
                  </div>
                  <div>
                    <dt>状态</dt>
                    <dd>{shipmentStatusLabel(detail.shipment.status)}</dd>
                  </div>
                  <div>
                    <dt>签收时间</dt>
                    <dd>{formatDateTime(detail.shipment.received_at)}</dd>
                  </div>
                </dl>
              ) : (
                <p className="customer-muted">尚未登记回寄物流。</p>
              )}
            </section>
          </div>

          <section className="customer-panel">
            <div className="panel-heading">
              <h2>处理时间线</h2>
              <span className="panel-code">TIMELINE</span>
            </div>
            {detail.timeline.length > 0 ? (
              <div className="timeline">
                {detail.timeline.map((entry, index) => (
                  <div className="timeline-row" key={`${entry.status}-${index}`}>
                    <span className="timeline-dot" />
                    <time>{formatDateTime(entry.occurred_at)}</time>
                    <div>
                      <strong>{entry.label}</strong>
                      <p>{entry.status}</p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="customer-muted">暂无处理记录。</p>
            )}
          </section>

          {confirmCancel && (
            <ConfirmDialog
              busy={cancelling}
              confirmLabel="确认撤销"
              onCancel={() => setConfirmCancel(false)}
              onConfirm={() => void cancel()}
              title="确认撤销退货申请"
            >
              <p>
                撤销后，这笔退货申请将结束。只有在尚未进入回寄流程时才能撤销，撤销后不可恢复。
              </p>
            </ConfirmDialog>
          )}
        </>
      )}
    </section>
  );
}
