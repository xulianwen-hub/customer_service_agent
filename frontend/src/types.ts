export type UserId = "demo-user-a" | "demo-user-b";

export type AppPhase =
  | "idle"
  | "streaming"
  | "awaiting_confirmation"
  | "confirming"
  | "error";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
}

export interface ConfirmationPayload {
  action: string;
  order_id: string;
  product_name: string;
  quantity: number;
  reason: string;
  question: string;
}

export type TraceStatus = "running" | "done" | "waiting";

export interface TraceStep {
  id: string;
  tool: string;
  label: string;
  detail: string;
  status: TraceStatus;
}

export interface Scenario {
  id: string;
  index: string;
  title: string;
  description: string;
  message: string;
}

export interface StreamEvent {
  name: string;
  data: Record<string, unknown>;
}

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}
