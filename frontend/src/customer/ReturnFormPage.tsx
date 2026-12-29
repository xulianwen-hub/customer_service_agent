import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ConfirmDialog } from "./ConfirmDialog";
import {
  createReturn,
  getOrder,
  getReturnEligibility,
  type OrderDetail,
  type OrderItem,
  type ReturnEligibility,
} from "./customerApi";
import {
  formatDateTime,
  formatMoney,
  orderStatusLabel,
} from "./format";

function randomId(): string {
  return typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function ReturnFormPage() {
  const { orderId = "" } = useParams<{ orderId: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [selectedItemId, setSelectedItemId] = useState(
    searchParams.get("item") ?? "",
  );
  const [quantity, setQuantity] = useState(1);
  const [reason, setReason] = useState("");
  const [eligibility, setEligibility] = useState<ReturnEligibility | null>(null);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const idempotencyKey = useRef<string | null>(null);

  const selectedItem: OrderItem | undefined = order?.items.find(
    (item) => item.order_item_id === selectedItemId,
  );

  async function loadOrder() {
    if (!orderId) {
      setError("订单号缺失。");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const next = await getOrder(orderId);
      setOrder(next);
      const fromQuery = searchParams.get("item") ?? "";
      const selected =
        next.items.find((item) => item.order_item_id === fromQuery) ??
        next.items[0];
      setSelectedItemId(selected?.order_item_id ?? "");
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载订单，请稍后重试。",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadOrder();
  }, [orderId]);

  useEffect(() => {
    if (!orderId || !selectedItemId) {
      setEligibility(null);
      return;
    }
    let active = true;
    setChecking(true);
    setEligibility(null);
    setError(null);
    void getReturnEligibility(orderId, selectedItemId, quantity)
      .then((next) => {
        if (active) {
          setEligibility(next);
        }
      })
      .catch((caught) => {
        if (active) {
          setError(
            caught instanceof Error
              ? caught.message
              : "无法检查退货资格，请稍后重试。",
          );
        }
      })
      .finally(() => {
        if (active) {
          setChecking(false);
        }
      });
    return () => {
      active = false;
    };
  }, [orderId, selectedItemId, quantity]);

  function chooseItem(nextItemId: string) {
    setSelectedItemId(nextItemId);
    setQuantity(1);
    setReason("");
    idempotencyKey.current = null;
    setError(null);
  }

  function changeQuantity(nextValue: number) {
    const max = selectedItem?.quantity ?? 1;
    setQuantity(Math.max(1, Math.min(max, nextValue || 1)));
    idempotencyKey.current = null;
    setError(null);
  }

  async function submit() {
    if (!order || !selectedItem || !eligibility?.eligible) {
      return;
    }
    setSubmitting(true);
    setError(null);
    if (!idempotencyKey.current) {
      idempotencyKey.current = randomId();
    }
    try {
      const ticket = await createReturn(
        {
          order_id: order.order_id,
          order_item_id: selectedItem.order_item_id,
          quantity,
          reason: reason.trim(),
        },
        idempotencyKey.current,
      );
      setConfirmOpen(false);
      navigate(`/returns/${encodeURIComponent(ticket.ticket_no)}`);
    } catch (caught) {
      setConfirmOpen(false);
      setError(
        caught instanceof Error ? caught.message : "退货申请提交失败。",
      );
    } finally {
      setSubmitting(false);
    }
  }

  const submitDisabled =
    submitting ||
    checking ||
    !eligibility?.eligible ||
    !reason.trim() ||
    !selectedItem;

  return (
    <section className="customer-page">
      <Link className="customer-back-link" to={`/orders/${encodeURIComponent(orderId)}`}>
        ← 返回订单详情
      </Link>

      {error && (
        <div className="customer-alert error" role="alert">
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="customer-state">正在加载订单…</div>
      ) : !order ? (
        <div className="customer-empty">
          <h2>找不到这张订单</h2>
          <p>订单不存在，或者不属于当前登录账号。</p>
        </div>
      ) : (
        <>
          <header className="customer-page-head">
            <div>
              <span className="customer-kicker">RETURN REQUEST</span>
              <h1>申请退货</h1>
              <p>
                订单 {order.order_id} · {orderStatusLabel(order.status)}
              </p>
            </div>
            <span
              className={`status-pill status-${order.status.toLowerCase()}`}
            >
              {orderStatusLabel(order.status)}
            </span>
          </header>

          <div className="return-form-layout">
            <section className="customer-panel">
              <div className="panel-heading">
                <h2>选择商品</h2>
                <span className="panel-code">ITEM</span>
              </div>
              <label className="customer-field">
                <span>退货商品</span>
                <select
                  disabled={submitting}
                  onChange={(event) => chooseItem(event.target.value)}
                  value={selectedItemId}
                >
                  {order.items.map((item) => (
                    <option key={item.order_item_id} value={item.order_item_id}>
                      {item.product_name}（数量 {item.quantity}）
                    </option>
                  ))}
                </select>
              </label>

              {selectedItem && (
                <div className="return-item-preview">
                  <div>
                    <strong>{selectedItem.product_name}</strong>
                    <span>商品编号 {selectedItem.order_item_id}</span>
                  </div>
                  <span>{formatMoney(selectedItem.unit_price_cents)}</span>
                </div>
              )}

              <label className="customer-field">
                <span>退货数量</span>
                <input
                  disabled={submitting}
                  max={selectedItem?.quantity ?? 1}
                  min={1}
                  onChange={(event) =>
                    changeQuantity(Number(event.target.value))
                  }
                  type="number"
                  value={quantity}
                />
              </label>

              <label className="customer-field">
                <span>退货原因</span>
                <textarea
                  disabled={submitting}
                  maxLength={1000}
                  onChange={(event) => {
                    setReason(event.target.value);
                    idempotencyKey.current = null;
                    setError(null);
                  }}
                  placeholder="请描述商品问题，例如：音质不符合预期、包装破损。"
                  rows={5}
                  value={reason}
                />
              </label>
            </section>

            <aside className="customer-panel return-check-panel">
              <div className="panel-heading">
                <h2>资格检查</h2>
                <span className="panel-code">CHECK</span>
              </div>
              {checking ? (
                <p className="customer-muted">正在检查退货资格…</p>
              ) : eligibility ? (
                <>
                  <div
                    className={`eligibility-result ${
                      eligibility.eligible ? "eligible" : "ineligible"
                    }`}
                  >
                    <strong>
                      {eligibility.eligible ? "可以申请退货" : "当前无法申请退货"}
                    </strong>
                    <p>{eligibility.reason}</p>
                  </div>
                  <dl className="order-facts">
                    <div>
                      <dt>最多可退</dt>
                      <dd>{eligibility.max_returnable_quantity} 件</dd>
                    </div>
                    <div>
                      <dt>申请截止</dt>
                      <dd>
                        {eligibility.deadline
                          ? formatDateTime(eligibility.deadline)
                          : "—"}
                      </dd>
                    </div>
                  </dl>
                </>
              ) : (
                <p className="customer-muted">选择商品后检查退货资格。</p>
              )}
              <button
                className="button primary return-submit"
                disabled={submitDisabled}
                onClick={() => setConfirmOpen(true)}
                type="button"
              >
                提交退货申请
              </button>
              <p className="customer-note">
                提交前会再次显示商品、数量和原因，确认后才会创建工单。
              </p>
            </aside>
          </div>

          {confirmOpen && selectedItem && (
            <ConfirmDialog
              busy={submitting}
              confirmLabel="确认提交"
              onCancel={() => setConfirmOpen(false)}
              onConfirm={() => void submit()}
              title="确认提交退货申请"
            >
              <dl className="confirm-facts">
                <div>
                  <dt>订单号</dt>
                  <dd>{order.order_id}</dd>
                </div>
                <div>
                  <dt>商品</dt>
                  <dd>{selectedItem.product_name}</dd>
                </div>
                <div>
                  <dt>数量</dt>
                  <dd>{quantity} 件</dd>
                </div>
                <div>
                  <dt>原因</dt>
                  <dd>{reason.trim()}</dd>
                </div>
              </dl>
              <p>确认后会生成一张待审核的退货工单，可在“退货”中查看进度。</p>
            </ConfirmDialog>
          )}
        </>
      )}
    </section>
  );
}
