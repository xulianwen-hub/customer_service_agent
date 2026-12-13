import type { StreamEvent, UserId } from "./types";

interface StreamRequestOptions {
  path: string;
  body: Record<string, unknown>;
  userId: UserId;
  signal: AbortSignal;
  onEvent: (event: StreamEvent) => void;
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
  userId,
  signal,
  onEvent,
}: StreamRequestOptions): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-User-Id": userId,
      Accept: "text/event-stream",
    },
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
