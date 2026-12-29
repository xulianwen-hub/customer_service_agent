import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";

import {
  listUnreadNotifications,
  markNotificationRead,
  streamChat,
} from "./api";
import { Icon } from "./Icon";
import type {
  AppPhase,
  ChatMessage,
  ConfirmationPayload,
  AgentCapability,
  TraceStep,
  UserId,
} from "./types";

const CAPABILITIES: AgentCapability[] = [
  {
    id: "orders",
    index: "01",
    title: "订单查询",
    description: "查看本人订单与状态",
    samplePrompt: "帮我查看最近的订单，并介绍一下订单状态。",
  },
  {
    id: "logistics",
    index: "02",
    title: "物流跟踪",
    description: "查询包裹运输进度",
    samplePrompt: "帮我查询订单 202600001 的物流，为什么一直没有更新？",
  },
  {
    id: "return",
    index: "03",
    title: "退货申请",
    description: "资格校验与人工确认",
    samplePrompt:
      "我要退订单 202600002 里的降噪蓝牙耳机，数量 1，原因是不符合预期。",
  },
  {
    id: "policy",
    index: "04",
    title: "售后政策",
    description: "退换与退款规则",
    samplePrompt: "定制商品支持七天无理由退货吗？",
  },
  {
    id: "handoff",
    index: "05",
    title: "人工客服",
    description: "登记人工受理编号",
    samplePrompt: "这个问题一直没有解决，请帮我转人工客服。",
  },
];

const TOOL_META: Record<string, { label: string; detail: string }> = {
  list_orders: { label: "查询订单列表", detail: "检索当前用户订单" },
  get_order: { label: "查询订单详情", detail: "读取订单与商品明细" },
  get_logistics: { label: "查询物流信息", detail: "读取最新物流轨迹" },
  check_return_eligibility: {
    label: "检查退货资格",
    detail: "核验期限、状态与可退数量",
  },
  prepare_return: {
    label: "准备退货申请",
    detail: "保存草稿、核验资格并等待确认",
  },
  create_return_ticket: {
    label: "创建售后工单",
    detail: "确认后创建售后工单",
  },
  transfer_to_human: {
    label: "登记人工客服",
    detail: "登记人工受理请求",
  },
};

const IDLE_TRACE: TraceStep[] = [
  {
    id: "idle-intent",
    tool: "intent",
    label: "意图识别",
    detail: "等待您的售后问题",
    status: "waiting",
  },
  {
    id: "idle-tools",
    tool: "tools",
    label: "业务处理",
    detail: "按需调用订单、物流与退货能力",
    status: "waiting",
  },
  {
    id: "idle-confirm",
    tool: "confirmation",
    label: "人工确认",
    detail: "涉及工单的操作由您确认",
    status: "waiting",
  },
];

const PHASE_LABELS: Record<AppPhase, string> = {
  idle: "就绪",
  streaming: "生成中",
  awaiting_confirmation: "等待确认",
  confirming: "恢复处理中",
  error: "需要处理",
};

function newId(): string {
  return typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random()}`;
}

function conversationLabel(conversationId: string | null): string {
  if (!conversationId) {
    return "会话 / 新会话";
  }
  return `会话 / ${conversationId.slice(0, 8).toUpperCase()}`;
}

function isBusy(phase: AppPhase): boolean {
  return (
    phase === "streaming" ||
    phase === "confirming" ||
    phase === "awaiting_confirmation"
  );
}

interface ConversationSession {
  conversationId: string | null;
  messages: ChatMessage[];
  trace: TraceStep[];
  confirmation: ConfirmationPayload | null;
  phase: AppPhase;
  error: string | null;
  input: string;
}

const GENERAL_SESSION = "general";

function createEmptySession(): ConversationSession {
  return {
    conversationId: null,
    messages: [],
    trace: [],
    confirmation: null,
    phase: "idle",
    error: null,
    input: "",
  };
}

function ConfirmationCard({
  confirmation,
  status,
  onAnswer,
}: {
  confirmation: ConfirmationPayload;
  status: "pending" | "confirmed" | "cancelled";
  onAnswer: (answer: "confirm" | "cancel") => void;
}) {
  const isCancellation = confirmation.action === "cancel_return_ticket";
  return (
    <div className={`confirmation-card confirmation-${status}`}>
      <div className="confirmation-top">
        <span className="approval-icon">!</span>
        <span className="approval-title">请确认操作</span>
        <span className="approval-tag">
          {status === "pending"
            ? "等待确认"
            : status === "confirmed"
              ? "已确认"
              : "已取消"}
        </span>
      </div>
      <p className="confirmation-question">{confirmation.question}</p>
      <div className="confirmation-grid">
        {isCancellation ? (
          <>
            <div className="confirmation-cell">
              <span className="cell-label">退货工单</span>
              <span className="cell-value">{confirmation.ticket_no}</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">订单号</span>
              <span className="cell-value">{confirmation.order_id}</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">商品</span>
              <span className="cell-value">{confirmation.product_name}</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">当前状态</span>
              <span className="cell-value">{confirmation.current_status}</span>
            </div>
          </>
        ) : (
          <>
            <div className="confirmation-cell">
              <span className="cell-label">订单号</span>
              <span className="cell-value">{confirmation.order_id}</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">商品</span>
              <span className="cell-value">{confirmation.product_name}</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">数量</span>
              <span className="cell-value">{confirmation.quantity} 件</span>
            </div>
            <div className="confirmation-cell">
              <span className="cell-label">原因</span>
              <span className="cell-value">{confirmation.reason}</span>
            </div>
          </>
        )}
      </div>
      {status === "pending" ? (
        <div className="confirmation-actions">
          <button className="button" onClick={() => onAnswer("cancel")}>
            {isCancellation ? "暂不撤销" : "取消"}
          </button>
          <button
            className="button primary"
            onClick={() => onAnswer("confirm")}
          >
            {isCancellation ? "确认撤销" : "确认提交"}
          </button>
        </div>
      ) : (
        <div className="confirmation-outcome">
          {status === "confirmed"
            ? isCancellation
              ? "已确认撤销申请"
              : "已确认提交退货申请"
            : isCancellation
              ? "已暂不撤销，申请保持不变"
              : "已取消本次申请"}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [userId, setUserId] = useState<UserId>("demo-user-a");
  const [sessions, setSessions] = useState<
    Record<string, ConversationSession>
  >({});
  const [pendingExample, setPendingExample] = useState<string | null>(null);
  const [modal, setModal] = useState<"architecture" | null>(null);
  const abortControllers = useRef<Record<string, AbortController>>({});
  const seenNotifications = useRef<Set<string>>(new Set());
  const inputRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const activeSessionKey = GENERAL_SESSION;
  const currentSession =
    sessions[activeSessionKey] ?? createEmptySession();
  const {
    conversationId,
    messages,
    trace,
    confirmation,
    phase,
    error,
    input,
  } = currentSession;

  function updateSession(
    key: string,
    updater: (session: ConversationSession) => ConversationSession,
  ) {
    setSessions((current) => ({
      ...current,
      [key]: updater(current[key] ?? createEmptySession()),
    }));
  }

  function setInput(value: string) {
    setPendingExample(null);
    updateSession(activeSessionKey, (session) => ({
      ...session,
      input: value,
    }));
  }

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [confirmation, messages]);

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

  useEffect(() => {
    const controller = new AbortController();
    async function pollNotifications() {
      try {
        const notifications = await listUnreadNotifications(
          userId,
          controller.signal,
        );
        for (const notification of notifications) {
          if (seenNotifications.current.has(notification.notification_id)) {
            continue;
          }
          seenNotifications.current.add(notification.notification_id);
          updateSession(GENERAL_SESSION, (session) => ({
            ...session,
            messages: [
              ...session.messages,
              {
                id: notification.notification_id,
                role: "assistant",
                kind: "notification",
                text: `**${notification.title}**\n\n${notification.content}`,
              },
            ],
          }));
          void markNotificationRead(
            userId,
            notification.notification_id,
          ).catch(() => undefined);
        }
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === "AbortError") {
          return;
        }
      }
    }

    void pollNotifications();
    const timer = window.setInterval(() => {
      void pollNotifications();
    }, 1500);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [userId]);

  function resetCurrentConversation() {
    abortControllers.current[activeSessionKey]?.abort();
    delete abortControllers.current[activeSessionKey];
    setPendingExample(null);
    setSessions((current) => {
      const next = { ...current };
      delete next[activeSessionKey];
      return next;
    });
  }

  function clearCurrentError() {
    updateSession(activeSessionKey, (session) => ({
      ...session,
      error: null,
      phase: session.phase === "error" ? "idle" : session.phase,
    }));
  }

  function resetAllConversations() {
    Object.values(abortControllers.current).forEach((controller) =>
      controller.abort(),
    );
    abortControllers.current = {};
    setSessions({});
    setPendingExample(null);
  }

  function selectUser(nextUser: UserId) {
    if (nextUser === userId) {
      return;
    }
    setUserId(nextUser);
    resetAllConversations();
  }

  function applyStreamEvent(
    sessionKey: string,
    name: string,
    data: Record<string, unknown>,
    assistantId: string,
  ) {
    if (name === "session" && typeof data.conversation_id === "string") {
      updateSession(sessionKey, (session) => ({
        ...session,
        conversationId: data.conversation_id as string,
      }));
      return;
    }

    if (name === "token" && typeof data.text === "string") {
      updateSession(sessionKey, (session) => ({
        ...session,
        messages: session.messages.map((message) =>
          message.id === assistantId
            ? { ...message, text: message.text + data.text }
            : message,
        ),
      }));
      return;
    }

    if (name === "assistant_reset") {
      updateSession(sessionKey, (session) => ({
        ...session,
        messages: session.messages.map((message) =>
          message.id === assistantId ? { ...message, text: "" } : message,
        ),
      }));
      return;
    }

    if (name === "tool_start" && typeof data.tool === "string") {
      const meta = TOOL_META[data.tool] ?? {
        label: data.tool,
        detail: "执行业务处理",
      };
      updateSession(sessionKey, (session) => ({
        ...session,
        trace: [
          ...session.trace.filter(
            (step) => step.tool !== "awaiting_confirmation",
          ),
          {
            id: newId(),
            tool: data.tool as string,
            label: meta.label,
            detail: meta.detail,
            status: "running",
          },
        ],
      }));
      return;
    }

    if (name === "tool_end" && typeof data.tool === "string") {
      updateSession(sessionKey, (session) => {
        const nextTrace = [...session.trace];
        for (let index = nextTrace.length - 1; index >= 0; index -= 1) {
          if (
            nextTrace[index].tool === data.tool &&
            nextTrace[index].status === "running"
          ) {
            nextTrace[index] = { ...nextTrace[index], status: "done" };
            break;
          }
        }
        return { ...session, trace: nextTrace };
      });
      return;
    }

    if (name === "confirmation") {
      const confirmation = data as unknown as ConfirmationPayload;
      updateSession(sessionKey, (session) => ({
        ...session,
        confirmation,
        messages: [
          ...session.messages,
          {
            id: `confirmation-${newId()}`,
            role: "confirmation",
            text: "",
            confirmation,
            confirmationStatus: "pending",
          },
        ],
        trace: [
          ...session.trace.filter(
            (step) => step.tool !== "awaiting_confirmation",
          ),
          {
            id: "awaiting-confirmation",
            tool: "awaiting_confirmation",
            label: "等待确认",
            detail: "工单尚未创建，等待您的确认",
            status: "waiting",
          },
        ],
      }));
      return;
    }

    if (name === "done") {
      updateSession(sessionKey, (session) => ({
        ...session,
        phase:
          data.status === "awaiting_confirmation"
            ? "awaiting_confirmation"
            : "idle",
      }));
      return;
    }

    if (name === "error") {
      updateSession(sessionKey, (session) => ({
        ...session,
        error:
          typeof data.message === "string"
            ? data.message
            : "服务暂时无法处理该请求。",
        phase: "error",
      }));
    }
  }

  async function runTurn(
    sessionKey: string,
    path: string,
    body: Record<string, unknown>,
    userText: string,
  ) {
    const assistantId = newId();
    let streamError: string | null = null;
    const controller = new AbortController();
    abortControllers.current[sessionKey]?.abort();
    abortControllers.current[sessionKey] = controller;
    updateSession(sessionKey, (session) => ({
      ...session,
      error: null,
      confirmation: null,
      phase: "streaming",
      messages: [
        ...session.messages,
        { id: newId(), role: "user", text: userText },
        { id: assistantId, role: "assistant", text: "" },
      ],
    }));

    try {
      await streamChat({
        path,
        body,
        userId,
        signal: controller.signal,
        onEvent: ({ name, data }) => {
          if (name === "error") {
            streamError =
              typeof data.message === "string"
                ? data.message
                : "服务暂时无法处理该请求。";
          }
          applyStreamEvent(sessionKey, name, data, assistantId);
        },
      });
      if (streamError && path === "/api/chat/stream") {
        updateSession(sessionKey, (session) => ({
          ...session,
          input: userText,
        }));
        window.requestAnimationFrame(() => inputRef.current?.focus());
      }
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") {
        return;
      }
      const networkFailure =
        caught instanceof Error &&
        /Failed to fetch|NetworkError|Load failed/i.test(caught.message);
      const message = networkFailure
        ? "无法连接到客服服务。请重新双击桌面上的“启动安心售后”，然后重新发送问题。"
        : caught instanceof Error
          ? caught.message
          : "请求失败，请稍后重试。";
      updateSession(sessionKey, (session) => ({
        ...session,
        error: message,
        phase: "error",
        input: path === "/api/chat/stream" ? userText : session.input,
      }));
      if (path === "/api/chat/stream") {
        window.requestAnimationFrame(() => inputRef.current?.focus());
      }
    } finally {
      if (abortControllers.current[sessionKey] === controller) {
        delete abortControllers.current[sessionKey];
      }
    }
  }

  function sendMessage(text = input) {
    const message = text.trim();
    const session = sessions[activeSessionKey] ?? createEmptySession();
    if (!message || isBusy(session.phase)) {
      return;
    }
    setPendingExample(null);
    updateSession(activeSessionKey, (current) => ({
      ...current,
      input: "",
    }));
    void runTurn(
      activeSessionKey,
      "/api/chat/stream",
      {
        message,
        conversation_id: session.conversationId,
      },
      message,
    );
  }

  function useCapabilityExample(capability: AgentCapability) {
    if (isBusy(phase)) {
      return;
    }
    const example = capability.samplePrompt;
    if (!input.trim() || input.trim() === example) {
      setInput(example);
      window.requestAnimationFrame(() => inputRef.current?.focus());
      return;
    }
    setPendingExample(example);
  }

  function adoptPendingExample() {
    if (!pendingExample || isBusy(phase)) {
      return;
    }
    setInput(pendingExample);
    setPendingExample(null);
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }

  function answerConfirmation(answer: "confirm" | "cancel") {
    const session = sessions[activeSessionKey];
    if (!session?.confirmation || !session.conversationId) {
      return;
    }
    const isCancellation =
      session.confirmation.action === "cancel_return_ticket";
    const answerText = isCancellation
      ? answer === "confirm"
        ? "确认撤销退货申请"
        : "暂不撤销退货申请"
      : answer === "confirm"
        ? "确认提交退货申请"
        : "取消本次退货申请";
    updateSession(activeSessionKey, (current) => {
      let pendingIndex = -1;
      for (let index = current.messages.length - 1; index >= 0; index -= 1) {
        const message = current.messages[index];
        if (
          message.role === "confirmation" &&
          message.confirmationStatus === "pending"
        ) {
          pendingIndex = index;
          break;
        }
      }
      return {
        ...current,
        confirmation: null,
        phase: "confirming",
        messages: current.messages.map((message, index) =>
          index === pendingIndex
            ? {
                ...message,
                confirmationStatus:
                  answer === "confirm" ? "confirmed" : "cancelled",
              }
            : message,
        ),
        trace: current.trace.filter(
          (step) => step.tool !== "awaiting_confirmation",
        ),
      };
    });
    void runTurn(
      activeSessionKey,
      "/api/chat/confirm/stream",
      {
        conversation_id: session.conversationId,
        answer,
      },
      answerText,
    );
  }

  const currentTrace = trace.length > 0 ? trace : IDLE_TRACE;
  const showHero = messages.length === 0;
  const connectionError =
    error?.includes("无法连接到客服服务") ?? false;
  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <span>售后</span>
          </div>
          <div>
            <span className="brand-name">安心售后</span>
            <span className="brand-sub">售后智能服务</span>
          </div>
        </div>
        <div className="top-divider" />
        <div className="system-status">
          <span className="status-dot" />
          系统运行中
        </div>
        <div className="top-metrics">
          <div className="metric-pill">
            实时服务 <strong>在线</strong>
          </div>
          <button
            className="ghost-button"
            onClick={() => setModal("architecture")}
          >
            <Icon name="layers" size={13} />
            系统架构
          </button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-header">
            <p className="section-kicker">Agent 能做什么</p>
            <button
              className="icon-button"
              onClick={resetCurrentConversation}
              title="新建会话"
            >
              <Icon name="plus" size={14} />
            </button>
          </div>
          <div className="scenario-list" aria-label="Agent 能力列表">
            {CAPABILITIES.map((capability) => (
              <button
                aria-label={`在输入框中填入${capability.title}示例`}
                className="scenario capability"
                disabled={isBusy(phase)}
                key={capability.id}
                onClick={() => useCapabilityExample(capability)}
                type="button"
              >
                <span className="scenario-index">{capability.index}</span>
                <span className="scenario-copy">
                  <span className="scenario-title">{capability.title}</span>
                  <span className="scenario-desc">
                    {capability.description}
                  </span>
                </span>
              </button>
            ))}
          </div>
          <p className="capability-hint">
            点击可向下方输入框填入示例，不会切换会话。
          </p>

          <div className="sidebar-rule" />

          <div className="mini-status">
            <div>
              <span className="status-label">会话状态</span>
              <strong>{PHASE_LABELS[phase]}</strong>
            </div>
            <div>
              <span className="status-label">连接方式</span>
              <strong>实时连接</strong>
            </div>
          </div>

          <div className="identity-card">
            <div className="identity-label">当前用户</div>
            <div className="identity-person">
              <div className="avatar">{userId === "demo-user-a" ? "A" : "B"}</div>
              <div>
                <div className="identity-name">
                  {userId === "demo-user-a" ? "用户 A" : "用户 B"}
                </div>
                <div className="identity-meta">订单数据独立隔离</div>
              </div>
            </div>
            <div className="identity-switch">
              <button
                className={userId === "demo-user-a" ? "selected" : ""}
                onClick={() => selectUser("demo-user-a")}
              >
                用户 A
              </button>
              <button
                className={userId === "demo-user-b" ? "selected" : ""}
                onClick={() => selectUser("demo-user-b")}
              >
                用户 B
              </button>
            </div>
          </div>
        </aside>

        <main
          className={`main-panel ${
            pendingExample ? "has-example-suggestion" : ""
          }`}
        >
          <div className="context-bar">
            <span className="context-title">
              {showHero ? "智能客服" : "售后会话"}
            </span>
            <span className="context-type">
              {phase === "awaiting_confirmation"
                ? "等待您确认"
                : phase === "streaming" || phase === "confirming"
                  ? "正在处理"
                  : "在线服务"}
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
                  <span>安心售后客服</span>
                  <span>订单 / 物流 / 政策 / 退货</span>
                </span>
                <h1>
                  售后问题，
                  <br />
                  安心交给我们<span className="accent-dot">。</span>
                </h1>
                <p>
                  在下方一次说清您的问题。左侧列出的是当前 Agent
                  已具备的能力，点击可快速填入示例。
                </p>
              </div>

              <div className="hero-capabilities">
                <div>
                  <span>01</span>
                  <strong>业务数据驱动</strong>
                  <p>订单、物流与工单信息来自平台业务数据。</p>
                </div>
                <div>
                  <span>02</span>
                  <strong>关键操作确认</strong>
                  <p>退货工单在提交前暂停，由您确认后才会创建。</p>
                </div>
                <div>
                  <span>03</span>
                  <strong>会话进度可恢复</strong>
                  <p>多轮咨询自动衔接，处理状态安全保存。</p>
                </div>
              </div>
            </section>
          ) : (
            <section className="conversation" ref={scrollRef}>
              {error && (
                <div className="error-banner" role="alert">
                  <span>!</span>
                  <div>
                    <strong>请求未完成</strong>
                    <p>{error}</p>
                    <p className="error-hint">
                      {connectionError
                        ? "服务已停止。重新启动后，可直接发送下方已恢复的问题。"
                        : input
                        ? "输入已恢复到下方，可修改后重新运行，或新建会话。"
                        : "请新建会话后重新咨询，避免沿用异常中的会话状态。"}
                    </p>
                    <div className="error-actions">
                      <button
                        className="error-action"
                        onClick={resetCurrentConversation}
                      >
                        新建会话
                      </button>
                    </div>
                  </div>
                  <button onClick={clearCurrentError}>
                    <Icon name="close" size={13} />
                  </button>
                </div>
              )}
              {messages.map((message) =>
                message.role === "confirmation" &&
                message.confirmation ? (
                  <ConfirmationCard
                    confirmation={message.confirmation}
                    key={message.id}
                    onAnswer={answerConfirmation}
                    status={message.confirmationStatus ?? "pending"}
                  />
                ) : message.role === "user" ? (
                  <div className="user-message" key={message.id}>
                    <div className="user-bubble">{message.text}</div>
                  </div>
                ) : (
                  <div
                    className={`assistant ${
                      message.kind === "notification"
                        ? "notification-message"
                        : ""
                    }`}
                    key={message.id}
                  >
                    <div className="assistant-head">
                      <div className="assistant-symbol" />
                      <span className="assistant-name">安心售后客服</span>
                      <span className="assistant-state">
                        {message.kind === "notification"
                          ? "主动通知"
                          : phase === "streaming"
                          ? "正在处理"
                          : phase === "awaiting_confirmation"
                            ? "等待确认"
                            : phase === "error"
                              ? "回复失败"
                              : "已回复"}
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
                    ) : phase === "error" ? (
                      <div className="failed-response">未收到模型回复</div>
                    ) : phase === "streaming" || phase === "confirming" ? (
                      <div className="thinking-line">
                        <span />
                        <span />
                        <span />
                        正在整理回复
                      </div>
                    ) : null}
                  </div>
                ),
              )}

            </section>
          )}

          <div className="composer-wrap">
            {pendingExample && (
              <div className="prompt-suggestion" role="status">
                <span>当前已有草稿，示例不会自动覆盖。</span>
                <button
                  disabled={isBusy(phase)}
                  onClick={adoptPendingExample}
                  type="button"
                >
                  采用示例
                </button>
                <button
                  aria-label="关闭示例提示"
                  className="prompt-suggestion-close"
                  onClick={() => setPendingExample(null)}
                  type="button"
                >
                  ×
                </button>
              </div>
            )}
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
                    : "请输入售后问题，按回车发送…"
                }
                ref={inputRef}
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
              <div className="trace-title">执行过程</div>
              <div className="trace-sub">任务处理 / 实时状态</div>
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

          <div className="quality-card safeguard-card">
            <div className="quality-head">
              <span className="quality-title">服务保障</span>
            </div>
            <div className="safeguard-list">
              <div>
                <Icon name="check" size={11} />
                <span>仅可查询当前账号的订单</span>
              </div>
              <div>
                <Icon name="check" size={11} />
                <span>退货工单提交前由您确认</span>
              </div>
              <div>
                <Icon name="check" size={11} />
                <span>重复提交不会生成多张工单</span>
              </div>
            </div>
            <button
              className="architecture-link"
              onClick={() => setModal("architecture")}
            >
              <span>了解服务架构</span>
              <span>查看详情 ↗</span>
            </button>
          </div>
        </aside>
      </div>

      {modal === "architecture" && (
        <div
          aria-label="系统架构"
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
                <span className="modal-kicker">系统架构</span>
                <h2>智能客服系统架构</h2>
              </div>
              <button
                className="icon-button"
                onClick={() => setModal(null)}
                title="关闭"
              >
                <Icon name="close" size={16} />
              </button>
            </div>

            <div className="architecture-grid">
              <div className="architecture-node">
                <span>01 / 客户端</span>
                <strong>智能客服控制台</strong>
                <p>实时呈现回复内容、业务处理过程与确认状态。</p>
              </div>
              <div className="architecture-connector">→</div>
              <div className="architecture-node">
                <span>02 / 服务接口</span>
                <strong>后端服务</strong>
                <p>负责身份识别、请求校验、错误处理与会话隔离。</p>
              </div>
              <div className="architecture-connector">→</div>
              <div className="architecture-node">
                <span>03 / 任务编排</span>
                <strong>智能体编排引擎</strong>
                <p>协调模型与业务工具，处理人工确认、暂停与恢复。</p>
              </div>
              <div className="architecture-connector">→</div>
              <div className="architecture-node">
                <span>04 / 业务能力</span>
                <strong>业务工具与数据存储</strong>
                <p>查询订单物流，核验退货资格并安全创建售后工单。</p>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
