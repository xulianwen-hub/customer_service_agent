import { useEffect, useState } from "react";

import { useRequiredAuth } from "./auth/AuthProvider";
import {
  getOpsTicket,
  listDeadLetters,
  listOpsTickets,
  OpsApiError,
  runOpsCommand,
  requeueDeadLetter,
  type OpsOutboxEvent,
  type OpsTicketDetail,
  type OpsTicketSummary,
} from "./opsApi";

const STATUSES = [
  ["", "全部状态"],
  ["PENDING_REVIEW", "待审核"],
  ["APPROVED_AWAITING_SHIPMENT", "待寄回"],
  ["IN_TRANSIT", "运输中"],
  ["RECEIVED", "仓库已签收"],
  ["INSPECTING", "质检中"],
  ["REFUNDING", "退款中"],
  ["REFUND_FAILED", "退款异常"],
  ["COMPLETED", "退款完成"],
  ["REJECTED", "审核拒绝"],
  ["INSPECTION_FAILED", "质检失败"],
  ["CANCELLED", "用户撤销"],
] as const;

function idempotencyKey(): string {
  return typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function money(cents: number, currency: string): string {
  return `${(cents / 100).toFixed(2)} ${currency}`;
}

export default function OpsApp() {
  const { principal, logout } = useRequiredAuth();
  const isSupervisor = principal.roles.includes("SUPERVISOR");
  const roleLabel = isSupervisor ? "主管" : "售后客服";
  const [statusFilter, setStatusFilter] = useState("");
  const [assignedToMe, setAssignedToMe] = useState(false);
  const [tickets, setTickets] = useState<OpsTicketSummary[]>([]);
  const [deadLetters, setDeadLetters] = useState<OpsOutboxEvent[]>([]);
  const [selectedTicketNo, setSelectedTicketNo] = useState<string | null>(null);
  const [detail, setDetail] = useState<OpsTicketDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState("");
  const [inspectionNotes, setInspectionNotes] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [carrier, setCarrier] = useState("");
  const [trackingNo, setTrackingNo] = useState("");

  async function loadTickets(): Promise<void> {
    try {
      setTickets(
        await listOpsTickets({
          status: statusFilter,
          assignedToMe,
        }),
      );
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "无法加载退货工单。",
      );
    }
  }

  async function loadDeadLetters(): Promise<void> {
    try {
      setDeadLetters(await listDeadLetters());
    } catch {
      setDeadLetters([]);
    }
  }

  async function loadDetail(ticketNo: string): Promise<void> {
    try {
      const next = await getOpsTicket(ticketNo);
      setDetail(next);
    } catch (caught) {
      setDetail(null);
      setError(
        caught instanceof Error ? caught.message : "无法加载工单详情。",
      );
    }
  }

  useEffect(() => {
    void loadTickets();
    void loadDeadLetters();
  }, [statusFilter, assignedToMe]);

  // Refund delivery is asynchronous; keep the open ticket and its list row in sync.
  useEffect(() => {
    if (!selectedTicketNo || detail?.status !== "REFUNDING") {
      return;
    }
    const timer = window.setInterval(() => {
      void loadDetail(selectedTicketNo);
      void loadTickets();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [selectedTicketNo, detail?.status]);

  async function chooseTicket(ticketNo: string): Promise<void> {
    setSelectedTicketNo(ticketNo);
    setError(null);
    setMessage(null);
    await loadDetail(ticketNo);
  }

  async function command(
    suffix: string,
    body?: Record<string, unknown>,
  ): Promise<void> {
    if (!selectedTicketNo) {
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await runOpsCommand(
        selectedTicketNo,
        suffix,
        idempotencyKey(),
        body,
      );
      setMessage(result.message);
      setReviewNotes("");
      setInspectionNotes("");
      setNoteContent("");
      setCarrier("");
      setTrackingNo("");
      await Promise.all([
        loadDetail(selectedTicketNo),
        loadTickets(),
        loadDeadLetters(),
      ]);
    } catch (caught) {
      if (caught instanceof OpsApiError && caught.status === 409) {
        setError(`${caught.message} 已刷新最新状态。`);
        await loadDetail(selectedTicketNo);
      } else {
        setError(
          caught instanceof Error ? caught.message : "操作未能完成。",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function requeue(eventId: string): Promise<void> {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const event = await requeueDeadLetter(eventId);
      setMessage(
        `${event.event_id} 已重新进入队列，累计重投 ${event.requeue_count} 次。`,
      );
      await loadDeadLetters();
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "死信重投未能完成。",
      );
    } finally {
      setBusy(false);
    }
  }

  const assignedToCurrent = detail?.assigned_operator_id === principal.id;
  const canRelease =
    detail?.assigned_operator_id != null &&
    (assignedToCurrent || isSupervisor);

  return (
    <div className="ops-shell">
      <header className="ops-header">
        <div>
          <span className="ops-kicker">SHOPCARE OPERATIONS</span>
          <h1>售后退货工作台</h1>
        </div>
        <div className="ops-operator">
          <span className="ops-operator-name">{principal.display_name}</span>
          <small>{roleLabel}</small>
          <button
            className="ops-logout"
            onClick={() => void logout()}
            type="button"
          >
            退出
          </button>
        </div>
        <a href="/">返回用户客服</a>
      </header>

      <div className="ops-workspace">
        <aside className="ops-list-panel">
          <div className="ops-filters">
            <select
              onChange={(event) => setStatusFilter(event.target.value)}
              value={statusFilter}
            >
              {STATUSES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <label>
              <input
                checked={assignedToMe}
                onChange={(event) => setAssignedToMe(event.target.checked)}
                type="checkbox"
              />
              只看我的
            </label>
          </div>
          <div className="ops-ticket-list">
            {tickets.length === 0 && (
              <p className="ops-empty">当前筛选条件下没有工单。</p>
            )}
            {tickets.map((ticket) => (
              <button
                className={`ops-ticket ${
                  selectedTicketNo === ticket.ticket_no ? "selected" : ""
                }`}
                key={ticket.ticket_no}
                onClick={() => void chooseTicket(ticket.ticket_no)}
              >
                <span>
                  <strong>{ticket.product_name}</strong>
                  <small>{ticket.ticket_no}</small>
                </span>
                <span className="ops-status">{ticket.status_label}</span>
                <small>
                  {ticket.assigned_operator_name ?? "未认领"} ·{" "}
                  {formatTime(ticket.updated_at)}
                </small>
              </button>
            ))}
          </div>
        </aside>

        <main className="ops-detail-panel">
          {error && <div className="ops-alert error">{error}</div>}
          {message && <div className="ops-alert success">{message}</div>}
          {deadLetters.length > 0 && (
            <div className="ops-alert error">
              <strong>发现 {deadLetters.length} 条支付投递死信。</strong>
              {deadLetters.map((event) => (
                <div className="ops-dead-letter" key={event.event_id}>
                  <span>
                    {event.event_type} · 已尝试 {event.attempt_count}/
                    {event.max_attempts} 次 · {event.last_error}
                  </span>
                  {isSupervisor ? (
                    <button
                      disabled={busy}
                      onClick={() => void requeue(event.event_id)}
                    >
                      重新投递
                    </button>
                  ) : (
                    <small>需主管重新投递</small>
                  )}
                </div>
              ))}
            </div>
          )}
          {!detail ? (
            <div className="ops-empty-state">
              <h2>选择一张退货工单</h2>
              <p>查看申请、物流、质检、退款及完整操作记录。</p>
            </div>
          ) : (
            <>
              <section className="ops-summary">
                <div>
                  <span className="ops-kicker">{detail.ticket_no}</span>
                  <h2>{detail.product_name}</h2>
                  <p>
                    订单 {detail.order_id} · 数量 {detail.quantity} · 用户{" "}
                    {detail.customer_id}
                  </p>
                  <p>退货原因：{detail.reason}</p>
                </div>
                <div className="ops-summary-status">
                  <span className="ops-status">{detail.status_label}</span>
                  <small>
                    {detail.assigned_operator_name ?? "未认领"} · v
                    {detail.version_id}
                  </small>
                </div>
              </section>

              <section className="ops-action-card">
                <div className="ops-section-title">
                  <h3>可执行操作</h3>
                  {detail.assigned_operator_id === null && (
                    <button
                      disabled={busy}
                      onClick={() => void command("claim")}
                    >
                      认领工单
                    </button>
                  )}
                  {canRelease && (
                    <button
                      disabled={busy}
                      onClick={() => void command("release")}
                    >
                      释放工单
                    </button>
                  )}
                </div>

                {detail.assigned_operator_id === null && (
                  <p className="ops-hint">先认领，再执行审核和处理动作。</p>
                )}
                {detail.assigned_operator_id !== null &&
                  !assignedToCurrent && (
                    <p className="ops-hint">
                      当前由 {detail.assigned_operator_name} 处理。
                    </p>
                  )}

                {assignedToCurrent &&
                  detail.status === "PENDING_REVIEW" && (
                    <div className="ops-form">
                      <textarea
                        onChange={(event) =>
                          setReviewNotes(event.target.value)
                        }
                        placeholder="审核备注；拒绝时必须填写原因"
                        value={reviewNotes}
                      />
                      <div className="ops-action-row">
                        <button
                          disabled={busy}
                          onClick={() =>
                            void command("approve", {
                              notes: reviewNotes,
                            })
                          }
                        >
                          审核通过
                        </button>
                        <button
                          disabled={busy || !reviewNotes.trim()}
                          onClick={() =>
                            void command("reject", {
                              notes: reviewNotes,
                            })
                          }
                        >
                          拒绝申请
                        </button>
                      </div>
                    </div>
                  )}

                {assignedToCurrent &&
                  detail.status === "APPROVED_AWAITING_SHIPMENT" && (
                    <div className="ops-form two-columns">
                      <input
                        onChange={(event) => setCarrier(event.target.value)}
                        placeholder="承运商"
                        value={carrier}
                      />
                      <input
                        onChange={(event) =>
                          setTrackingNo(event.target.value)
                        }
                        placeholder="回寄运单号"
                        value={trackingNo}
                      />
                      <button
                        disabled={
                          busy || !carrier.trim() || !trackingNo.trim()
                        }
                        onClick={() =>
                          void command("shipment", {
                            carrier,
                            tracking_no: trackingNo,
                          })
                        }
                      >
                        登记回寄物流
                      </button>
                    </div>
                  )}

                {assignedToCurrent && detail.status === "IN_TRANSIT" && (
                  <button
                    disabled={busy}
                    onClick={() => void command("shipment/received")}
                  >
                    确认仓库签收
                  </button>
                )}

                {assignedToCurrent && detail.status === "RECEIVED" && (
                  <button
                    disabled={busy}
                    onClick={() => void command("inspection/start")}
                  >
                    开始质检
                  </button>
                )}

                {assignedToCurrent && detail.status === "INSPECTING" && (
                  <div className="ops-form">
                    <textarea
                      onChange={(event) =>
                        setInspectionNotes(event.target.value)
                      }
                      placeholder="质检说明；不通过时必须填写原因"
                      value={inspectionNotes}
                    />
                    <div className="ops-action-row">
                      <button
                        disabled={busy}
                        onClick={() =>
                          void command("inspection/complete", {
                            result: "PASSED",
                            notes: inspectionNotes,
                          })
                        }
                      >
                        质检通过
                      </button>
                      <button
                        disabled={busy || !inspectionNotes.trim()}
                        onClick={() =>
                          void command("inspection/complete", {
                            result: "FAILED",
                            notes: inspectionNotes,
                          })
                        }
                      >
                        质检不通过
                      </button>
                    </div>
                  </div>
                )}

                {assignedToCurrent && detail.status === "REFUNDING" && (
                  <button
                    disabled={busy}
                    onClick={() => void command("refund")}
                  >
                    发起本地退款
                  </button>
                )}

                {assignedToCurrent && detail.status === "REFUND_FAILED" && (
                  <button
                    disabled={busy}
                    onClick={() => void command("refund/retry")}
                  >
                    重试退款
                  </button>
                )}
              </section>

              {assignedToCurrent && (
                <section className="ops-action-card">
                  <div className="ops-section-title">
                    <h3>内部备注</h3>
                  </div>
                  <div className="ops-form">
                    <textarea
                      onChange={(event) => setNoteContent(event.target.value)}
                      placeholder="备注仅售后人员可见，不会进入用户时间线"
                      value={noteContent}
                    />
                    <button
                      disabled={busy || !noteContent.trim()}
                      onClick={() =>
                        void command("notes", { content: noteContent })
                      }
                    >
                      添加备注
                    </button>
                  </div>
                </section>
              )}

              <div className="ops-info-grid">
                <section>
                  <h3>物流与质检</h3>
                  {detail.shipment ? (
                    <p>
                      {detail.shipment.carrier} ·{" "}
                      {detail.shipment.tracking_no} ·{" "}
                      {detail.shipment.status}
                    </p>
                  ) : (
                    <p>尚未登记回寄物流。</p>
                  )}
                  {detail.inspection && (
                    <p>
                      质检 {detail.inspection.result}：
                      {detail.inspection.notes || "无补充说明"}
                    </p>
                  )}
                </section>
                <section>
                  <h3>退款</h3>
                  {detail.refund ? (
                    <>
                      <p>
                        {money(
                          detail.refund.amount_cents,
                          detail.refund.currency,
                        )}{" "}
                        · {detail.refund.status}
                      </p>
                      {detail.refund.failure_message && (
                        <p className="ops-failure">
                          {detail.refund.failure_message}
                        </p>
                      )}
                      <p>{detail.refund.attempts.length} 次渠道尝试</p>
                    </>
                  ) : (
                    <p>尚未发起退款。</p>
                  )}
                </section>
              </div>

              <section className="ops-history">
                <h3>操作记录</h3>
                {detail.events.map((event, index) => (
                  <div className="ops-history-row" key={`${event.occurred_at}-${index}`}>
                    <time>{formatTime(event.occurred_at)}</time>
                    <span>
                      {event.event_type} · {event.actor_id}
                    </span>
                    <small>
                      {event.from_status ?? "新建"} → {event.to_status}
                    </small>
                  </div>
                ))}
              </section>

              <section className="ops-history">
                <h3>内部备注</h3>
                {detail.notes.length === 0 && <p>暂无备注。</p>}
                {detail.notes.map((note) => (
                  <div className="ops-note" key={note.note_id}>
                    <p>{note.content}</p>
                    <small>
                      {note.author_id} · {formatTime(note.created_at)}
                    </small>
                  </div>
                ))}
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
