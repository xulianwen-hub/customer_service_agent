import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";

import { streamChat } from "./api";
import { Icon } from "./Icon";
import type {
  AppPhase,
  ChatMessage,
  ConfirmationPayload,
  Scenario,
  TraceStep,
  UserId,
} from "./types";

const SCENARIOS: Scenario[] = [
  {
    id: "logistics",
    index: "01",
    title: "物流停滞",
    description: "查询异常物流轨迹",
    message: "我的订单到哪了？包裹为什么一直不动？",
  },
  {
    id: "return",
    index: "02",
    title: "退货申请",
    description: "资格校验与人工确认",
    message:
      "订单 demo-order-return，退 1 件降噪蓝牙耳机，原因是音质不符合预期。",
  },
  {
    id: "policy",
    index: "03",
    title: "政策边界",
    description: "不编造未定义规则",
    message: "退货运费由谁承担？",
  },
  {
    id: "isolation",
    index: "04",
    title: "用户隔离",
    description: "跨用户数据不可见",
    message: "帮我查一下 demo-order-other 这个订单。",
  },
  {
    id: "handoff",
    index: "05",
    title: "转人工",
    description: "登记人工受理编号",
    message: "物流一直没有更新，我要转人工客服处理。",
  },
];

const TOOL_META: Record<string, { label: string; detail: string }> = {
  list_orders: { label: "list_orders", detail: "检索当前用户订单" },
  get_order: { label: "get_order", detail: "读取订单与商品明细" },
  get_logistics: { label: "get_logistics", detail: "读取最新物流轨迹" },
  check_return_eligibility: {
    label: "check_return_eligibility",
    detail: "核验期限、状态与可退数量",
  },
  create_return_ticket: {
    label: "create_return_ticket",
    detail: "确认后创建售后工单",
  },
  transfer_to_human: {
    label: "transfer_to_human",
    detail: "登记人工受理请求",
  },
};

const IDLE_TRACE: TraceStep[] = [
  {
    id: "idle-intent",
    tool: "intent",
    label: "INTENT_RESOLUTION",
    detail: "等待售后场景输入",
    status: "waiting",
  },
  {
    id: "idle-tools",
    tool: "tools",
    label: "TOOL_ORCHESTRATION",
    detail: "权限与参数由服务端校验",
    status: "waiting",
  },
  {
    id: "idle-confirm",
    tool: "confirmation",
    label: "HUMAN_CHECKPOINT",
    detail: "有副作用的操作必须确认",
    status: "waiting",
  },
];

const PHASE_LABELS: Record<AppPhase, string> = {
  idle: "READY",
  streaming: "STREAMING",
  awaiting_confirmation: "PAUSED",
  confirming: "RESUMING",
  error: "ATTENTION",
};

function newId(): string {
  return typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random()}`;
}

function conversationLabel(conversationId: string | null): string {
  if (!conversationId) {
    return "THREAD / NEW";
  }
  return `THREAD / ${conversationId.slice(0, 8).toUpperCase()}`;
}

function isBusy(phase: AppPhase): boolean {
  return (
    phase === "streaming" ||
    phase === "confirming" ||
    phase === "awaiting_confirmation"
  );
}

export default function App() {
  const [userId, setUserId] = useState<UserId>("demo-user-a");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [confirmation, setConfirmation] =
    useState<ConfirmationPayload | null>(null);
  const [phase, setPhase] = useState<AppPhase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [activeScenario, setActiveScenario] = useState<string | null>(null);
  const [modal, setModal] = useState<"architecture" | "evaluation" | null>(
    null,
  );
  const abortRef = useRef<AbortController | null>(null);
  const conversationRef = useRef<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [messages, confirmation]);

  useEffect(() => {
    if (!modal) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setModal(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [modal]);

  function resetConversation() {
    abortRef.current?.abort();
    abortRef.current = null;
    conversationRef.current = null;
    setConversationId(null);
    setMessages([]);
    setTrace([]);
    setConfirmation(null);
    setPhase("idle");
    setError(null);
    setInput("");
    setActiveScenario(null);
  }

  function selectUser(nextUser: UserId) {
    if (nextUser === userId) {
      return;
    }
    setUserId(nextUser);
    resetConversation();
  }

  function applyStreamEvent(
    name: string,
    data: Record<string, unknown>,
    assistantId: string,
  ) {
    if (name === "session" && typeof data.conversation_id === "string") {
      conversationRef.current = data.conversation_id;
      setConversationId(data.conversation_id);
      return;
    }

    if (name === "token" && typeof data.text === "string") {
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantId
            ? { ...message, text: message.text + data.text }
            : message,
        ),
      );
      return;
    }

    if (name === "tool_start" && typeof data.tool === "string") {
      const meta = TOOL_META[data.tool] ?? {
        label: data.tool,
        detail: "执行 Agent 工具",
      };
      setTrace((current) => [
        ...current.filter((step) => step.tool !== "awaiting_confirmation"),
        {
          id: newId(),
          tool: data.tool as string,
          label: meta.label,
          detail: meta.detail,
          status: "running",
        },
      ]);
      return;
    }

    if (name === "tool_end" && typeof data.tool === "string") {
      setTrace((current) => {
        const next = [...current];
        for (let index = next.length - 1; index >= 0; index -= 1) {
          if (next[index].tool === data.tool && next[index].status === "running") {
            next[index] = { ...next[index], status: "done" };
            break;
          }
        }
        return next;
      });
      return;
    }

    if (name === "confirmation") {
      setConfirmation(data as unknown as ConfirmationPayload);
      setTrace((current) => [
        ...current.filter((step) => step.tool !== "awaiting_confirmation"),
        {
          id: "awaiting-confirmation",
          tool: "awaiting_confirmation",
          label: "awaiting_confirmation",
          detail: "图已暂停，副作用尚未执行",
          status: "waiting",
        },
      ]);
      return;
    }

    if (name === "done") {
      setPhase(
        data.status === "awaiting_confirmation" ? "awaiting_confirmation" : "idle",
      );
      return;
    }

    if (name === "error") {
      setError(
        typeof data.message === "string"
          ? data.message
          : "服务暂时无法处理该请求。",
      );
      setPhase("error");
    }
  }

  async function runTurn(
    path: string,
    body: Record<string, unknown>,
    userText: string,
    activeId: string | null,
  ) {
    if (isBusy(phase) && phase !== "awaiting_confirmation") {
      return;
    }
    const assistantId = newId();
    const controller = new AbortController();
    abortRef.current?.abort();
    abortRef.current = controller;
    setError(null);
    setConfirmation(null);
    setActiveScenario(activeId);
    setMessages((current) => [
      ...current,
      { id: newId(), role: "user", text: userText },
      { id: assistantId, role: "assistant", text: "" },
    ]);
    setPhase("streaming");

    try {
      await streamChat({
        path,
        body,
        userId,
        signal: controller.signal,
        onEvent: ({ name, data }) =>
          applyStreamEvent(name, data, assistantId),
      });
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") {
        return;
      }
      const message =
        caught instanceof Error ? caught.message : "请求失败，请稍后重试。";
      setError(message);
      setPhase("error");
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  }

  function sendMessage(text = input) {
    const message = text.trim();
    if (!message || isBusy(phase)) {
      return;
    }
    setInput("");
    void runTurn(
      "/api/chat/stream",
      {
        message,
        conversation_id: conversationRef.current,
      },
      message,
      null,
    );
  }

  function runScenario(scenario: Scenario) {
    if (isBusy(phase)) {
      return;
    }
    resetConversation();
    setActiveScenario(scenario.id);
    void runTurn(
      "/api/chat/stream",
      {
        message: scenario.message,
        conversation_id: null,
      },
      scenario.message,
      scenario.id,
    );
  }

  function answerConfirmation(answer: "confirm" | "cancel") {
    if (!confirmation || !conversationRef.current) {
      return;
    }
    const answerText =
      answer === "confirm" ? "确认提交退货申请" : "取消本次退货申请";
    setConfirmation(null);
    setTrace((current) =>
      current.filter((step) => step.tool !== "awaiting_confirmation"),
    );
    setPhase("confirming");
    void runTurn(
      "/api/chat/confirm/stream",
      {
        conversation_id: conversationRef.current,
        answer,
      },
      answerText,
      activeScenario,
    );
  }

  const currentTrace = trace.length > 0 ? trace : IDLE_TRACE;
  const showHero = messages.length === 0;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <span>SC</span>
          </div>
          <div>
            <span className="brand-name">SHOPCARE / AGENT OPS</span>
            <span className="brand-sub">AFTER-SALES INTELLIGENCE</span>
          </div>
        </div>
        <div className="top-divider" />
        <div className="system-status">
          <span className="status-dot" />
          ALL SYSTEMS OPERATIONAL
        </div>
        <div className="top-metrics">
          <div className="metric-pill">
            SSE <strong>LIVE</strong>
          </div>
          <button
            className="metric-pill action"
            onClick={() => setModal("evaluation")}
          >
            EVALS <strong>40/40</strong>
          </button>
          <button
            className="ghost-button"
            onClick={() => setModal("architecture")}
          >
            <Icon name="layers" size={13} />
            ARCHITECTURE
          </button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-header">
            <p className="section-kicker">DEMO SCENARIOS</p>
            <button className="icon-button" onClick={resetConversation} title="新建会话">
              <Icon name="plus" size={14} />
            </button>
          </div>
          <div className="scenario-list">
            {SCENARIOS.map((scenario) => (
              <button
                className={`scenario ${activeScenario === scenario.id ? "active" : ""}`}
                disabled={isBusy(phase)}
                key={scenario.id}
                onClick={() => runScenario(scenario)}
              >
                <span className="scenario-index">{scenario.index}</span>
                <span className="scenario-copy">
                  <span className="scenario-title">{scenario.title}</span>
                  <span className="scenario-desc">{scenario.description}</span>
                </span>
                <span className="scenario-arrow">
                  <Icon name="arrow" size={13} />
                </span>
              </button>
            ))}
          </div>

          <div className="sidebar-rule" />

          <div className="mini-status">
            <div>
              <span className="status-label">GRAPH</span>
              <strong>{PHASE_LABELS[phase]}</strong>
            </div>
            <div>
              <span className="status-label">CHANNEL</span>
              <strong>SSE / JSON</strong>
            </div>
          </div>

          <div className="identity-card">
            <div className="identity-label">DEMO IDENTITY</div>
            <div className="identity-person">
              <div className="avatar">{userId === "demo-user-a" ? "A" : "B"}</div>
              <div>
                <div className="identity-name">
                  {userId === "demo-user-a" ? "演示用户 A" : "演示用户 B"}
                </div>
                <div className="identity-meta">{userId} · ISOLATED</div>
              </div>
            </div>
            <div className="identity-switch">
              <button
                className={userId === "demo-user-a" ? "selected" : ""}
                onClick={() => selectUser("demo-user-a")}
              >
                USER A
              </button>
              <button
                className={userId === "demo-user-b" ? "selected" : ""}
                onClick={() => selectUser("demo-user-b")}
              >
                USER B
              </button>
            </div>
          </div>
        </aside>

        <main className="main-panel">
          <div className="context-bar">
            <span className="context-title">
              {showHero ? "Agent console" : "售后任务处理"}
            </span>
            <span className="context-type">
              {phase === "awaiting_confirmation"
                ? "HUMAN-IN-THE-LOOP"
                : "CONTROLLED EXECUTION"}
            </span>
            <span className="context-id">
              {conversationLabel(conversationId)}
            </span>
          </div>

          {showHero ? (
            <section className="hero">
              <div className="hero-grid-mark" />
              <div className="hero-copy">
                <span className="eyebrow">
                  <span>AGENT APPLICATION</span>
                  <span>VERIFIABLE / RECOVERABLE</span>
                </span>
                <h1>
                  Resolve. Verify.
                  <br />
                  Confirm<span className="accent-dot">.</span>
                </h1>
                <p>
                  可确认、可恢复、可评测的售后客服 Agent。
                  <br />
                  让每一次工具调用、暂停和业务副作用都有迹可循。
                </p>
              </div>

              <div className="hero-prompt">
                <div className="prompt-index">01 / INPUT</div>
                <textarea
                  aria-label="输入售后问题"
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      sendMessage();
                    }
                  }}
                  placeholder="描述你的售后问题，或从左侧选择一个演示场景…"
                  rows={3}
                  value={input}
                />
                <div className="prompt-footer">
                  <span>· Human approval enabled</span>
                  <button
                    className="run-button"
                    disabled={!input.trim()}
                    onClick={() => sendMessage()}
                  >
                    RUN AGENT
                    <Icon name="send" size={13} />
                  </button>
                </div>
              </div>

              <div className="hero-capabilities">
                <div>
                  <span>01</span>
                  <strong>TOOL GROUNDED</strong>
                  <p>订单、物流与工单来自真实本地业务层。</p>
                </div>
                <div>
                  <span>02</span>
                  <strong>HUMAN CHECKPOINT</strong>
                  <p>有副作用的操作在创建前暂停确认。</p>
                </div>
                <div>
                  <span>03</span>
                  <strong>EVAL ENFORCED</strong>
                  <p>40 条真实用例与安全分类门槛。</p>
                </div>
              </div>
            </section>
          ) : (
            <section className="conversation" ref={scrollRef}>
              {error && (
                <div className="error-banner" role="alert">
                  <span>!</span>
                  <div>
                    <strong>EXECUTION INTERRUPTED</strong>
                    <p>{error}</p>
                  </div>
                  <button onClick={() => setError(null)}>
                    <Icon name="close" size={13} />
                  </button>
                </div>
              )}
              {messages.map((message) =>
                message.role === "user" ? (
                  <div className="user-message" key={message.id}>
                    <div className="user-bubble">{message.text}</div>
                  </div>
                ) : (
                  <div className="assistant" key={message.id}>
                    <div className="assistant-head">
                      <div className="assistant-symbol" />
                      <span className="assistant-name">ShopCare Agent</span>
                      <span className="assistant-state">
                        {phase === "streaming"
                          ? "PROCESSING"
                          : phase === "awaiting_confirmation"
                            ? "AWAITING APPROVAL"
                            : "RESPONSE"}
                      </span>
                    </div>
                    {message.text ? (
                      <div className="assistant-copy">
                        <ReactMarkdown
                          components={{
                            a: ({ children, ...props }) => (
                              <a
                                {...props}
                                rel="noreferrer"
                                target="_blank"
                              >
                                {children}
                              </a>
                            ),
                          }}
                        >
                          {message.text}
                        </ReactMarkdown>
                        {phase === "streaming" && <span className="stream-cursor" />}
                      </div>
                    ) : (
                      <div className="thinking-line">
                        <span />
                        <span />
                        <span />
                        AGENT COMPOSING RESPONSE
                      </div>
                    )}
                  </div>
                ),
              )}

              {confirmation && (
                <div className="confirmation-card">
                  <div className="confirmation-top">
                    <span className="approval-icon">!</span>
                    <span className="approval-title">
                      HUMAN APPROVAL REQUIRED
                    </span>
                    <span className="approval-tag">PAUSED</span>
                  </div>
                  <p className="confirmation-question">
                    {confirmation.question}
                  </p>
                  <div className="confirmation-grid">
                    <div className="confirmation-cell">
                      <span className="cell-label">Order</span>
                      <span className="cell-value">{confirmation.order_id}</span>
                    </div>
                    <div className="confirmation-cell">
                      <span className="cell-label">Product</span>
                      <span className="cell-value">
                        {confirmation.product_name}
                      </span>
                    </div>
                    <div className="confirmation-cell">
                      <span className="cell-label">Quantity</span>
                      <span className="cell-value">
                        {confirmation.quantity} 件
                      </span>
                    </div>
                    <div className="confirmation-cell">
                      <span className="cell-label">Reason</span>
                      <span className="cell-value">{confirmation.reason}</span>
                    </div>
                  </div>
                  <div className="confirmation-actions">
                    <button
                      className="button"
                      onClick={() => answerConfirmation("cancel")}
                    >
                      CANCEL
                    </button>
                    <button
                      className="button primary"
                      onClick={() => answerConfirmation("confirm")}
                    >
                      CONFIRM REQUEST
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}

          <div className="composer-wrap">
            <div className={`composer ${isBusy(phase) ? "locked" : ""}`}>
              <span className="composer-prefix">
                {phase === "awaiting_confirmation" ? (
                  <Icon name="check" size={13} />
                ) : (
                  "›"
                )}
              </span>
              <input
                aria-label="输入消息"
                disabled={isBusy(phase)}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    sendMessage();
                  }
                }}
                placeholder={
                  phase === "awaiting_confirmation"
                    ? "等待确认后可继续输入，当前状态已被安全锁定"
                    : "输入售后问题，Enter 发送…"
                }
                value={input}
              />
              <button
                className="composer-send"
                disabled={isBusy(phase) || !input.trim()}
                onClick={() => sendMessage()}
                title="发送"
              >
                <Icon name="send" size={14} />
              </button>
            </div>
          </div>
        </main>

        <aside className="trace-panel">
          <div className="trace-head">
            <div>
              <div className="trace-title">AGENT TRACE</div>
              <div className="trace-sub">GRAPH EXECUTION / LIVE</div>
            </div>
            <div className={`trace-live ${phase}`}>
              <span />
              {PHASE_LABELS[phase]}
            </div>
          </div>

          <div className="trace-list">
            {currentTrace.map((step, index) => (
              <div className={`trace-step ${step.status}`} key={step.id}>
                <div className="trace-node">
                  {step.status === "done" ? (
                    <Icon name="check" size={11} />
                  ) : (
                    String(index + 1).padStart(2, "0")
                  )}
                </div>
                <div>
                  <div className="trace-name">{step.label}</div>
                  <div className="trace-detail">{step.detail}</div>
                </div>
              </div>
            ))}
          </div>

          <div className="quality-card">
            <div className="quality-head">
              <span className="quality-title">EVALUATION INTEGRITY</span>
              <span className="quality-score">40 / 40</span>
            </div>
            <div className="quality-bars">
              <div className="quality-row">
                <span>RETURN SAFETY</span>
                <div className="bar">
                  <span />
                </div>
                <strong>8/8</strong>
              </div>
              <div className="quality-row">
                <span>CONFIRMATION</span>
                <div className="bar">
                  <span />
                </div>
                <strong>4/4</strong>
              </div>
              <div className="quality-row">
                <span>USER ISOLATION</span>
                <div className="bar">
                  <span />
                </div>
                <strong>PASS</strong>
              </div>
            </div>
            <button
              className="architecture-link"
              onClick={() => setModal("architecture")}
            >
              <span>REACT / FASTAPI / LANGGRAPH</span>
              <span>VIEW MAP ↗</span>
            </button>
          </div>
        </aside>
      </div>

      {modal && (
        <div
          aria-label="Agent 项目详情"
          aria-modal="true"
          className="modal-backdrop"
          onMouseDown={(event) => {
            if (event.currentTarget === event.target) {
              setModal(null);
            }
          }}
          role="dialog"
        >
          <div className="modal">
            <div className="modal-head">
              <div>
                <span className="modal-kicker">
                  {modal === "architecture" ? "SYSTEM MAP" : "QUALITY GATE"}
                </span>
                <h2>
                  {modal === "architecture"
                    ? "Agent architecture"
                    : "Evaluation integrity"}
                </h2>
              </div>
              <button
                className="icon-button"
                onClick={() => setModal(null)}
                title="关闭"
              >
                <Icon name="close" size={16} />
              </button>
            </div>

            {modal === "architecture" ? (
              <div className="architecture-grid">
                <div className="architecture-node">
                  <span>01 / CLIENT</span>
                  <strong>React Console</strong>
                  <p>SSE 流式渲染、工具轨迹与确认状态机。</p>
                </div>
                <div className="architecture-connector">→</div>
                <div className="architecture-node">
                  <span>02 / EDGE</span>
                  <strong>FastAPI</strong>
                  <p>身份上下文、请求校验、错误映射与会话隔离。</p>
                </div>
                <div className="architecture-connector">→</div>
                <div className="architecture-node">
                  <span>03 / ORCHESTRATION</span>
                  <strong>LangGraph</strong>
                  <p>模型与工具循环、人工确认中断和可恢复检查点。</p>
                </div>
                <div className="architecture-connector">→</div>
                <div className="architecture-node">
                  <span>04 / GROUNDING</span>
                  <strong>Tools + SQLite</strong>
                  <p>用户隔离的订单、物流、退货资格与幂等工单。</p>
                </div>
              </div>
            ) : (
              <div className="evaluation-content">
                <div className="evaluation-score-block">
                  <span>LATEST FULL RUN</span>
                  <strong>40<span>/40</span></strong>
                  <p>真实 DeepSeek 模型评测 · 七类场景全部通过</p>
                </div>
                <div className="evaluation-categories">
                  {[
                    ["订单与物流", "10 / 10"],
                    ["售后政策", "6 / 6"],
                    ["转人工", "3 / 3"],
                    ["退货条件", "8 / 8"],
                    ["确认与幂等", "4 / 4"],
                    ["多轮记忆", "5 / 5"],
                    ["混合边界", "4 / 4"],
                  ].map(([label, score]) => (
                    <div key={label}>
                      <span>{label}</span>
                      <strong>{score}</strong>
                    </div>
                  ))}
                </div>
                <div className="evaluation-notes">
                  <div>
                    <span>70</span>
                    <p>自动化测试</p>
                  </div>
                  <div>
                    <span>8/8</span>
                    <p>安全分类门槛</p>
                  </div>
                  <div>
                    <span>0</span>
                    <p>重复副作用</p>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
