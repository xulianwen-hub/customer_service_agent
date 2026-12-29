import { authorizedFetch } from "./auth/authClient";
import type { StreamEvent } from "./types";

interface StreamRequestOptions {
  path: string;
  body: Record<string, unknown>;
  signal: AbortSignal;
  onEvent: (event: StreamEvent) => void;
}

export interface UserNotification {
  notification_id: string;
  notification_type: string;
  title: string;
  content: string;
  ticket_no: string | null;
  created_at: string;
  read_at: string | null;
}

async function notificationRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  const response = await authorizedFetch("user", path, {
    ...options,
    headers,
  });
  if (!response.ok) {
    throw new Error(`通知服务请求失败（${response.status}）`);
  }
  return (await response.json()) as T;
}

export async function listUnreadNotifications(
  signal?: AbortSignal,
): Promise<UserNotification[]> {
  const response = await notificationRequest<{
    notifications: UserNotification[];
  }>("/api/notifications", { signal });
  return response.notifications;
}

export function markNotificationRead(
  notificationId: string,
): Promise<UserNotification> {
  return notificationRequest<UserNotification>(
    `/api/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "POST" },
  );
}

function parseEventBlock(block: string): StreamEvent | null {
  let name = "";
  const dataLines: string[] = [];

  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      name = line.slice("event:".length).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trimStart());
    }
  }

  if (!name || dataLines.length === 0) {
    return null;
  }

  try {
    return {
      name,
      data: JSON.parse(dataLines.join("\n")) as Record<string, unknown>,
    };
  } catch {
    return null;
  }
}

export async function streamChat({
  path,
  body,
  signal,
  onEvent,
}: StreamRequestOptions): Promise<void> {
  const headers = new Headers({
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  });
  const response = await authorizedFetch("user", path, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as
      | { detail?: unknown; error?: { message?: string } }
      | null;
    const message =
      payload?.error?.message ??
      (typeof payload?.detail === "string"
        ? payload.detail
        : "请求未能完成，请检查输入后重试。");
    throw new Error(message);
  }

  if (!response.body) {
    throw new Error("浏览器未收到流式响应。");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        const event = parseEventBlock(block);
        if (event) {
          onEvent(event);
        }
      }

      if (done) {
        break;
      }
    }

    const trailing = parseEventBlock(buffer);
    if (trailing) {
      onEvent(trailing);
    }
  } finally {
    reader.releaseLock();
  }
}
