export type UserId = "demo-user-a" | "demo-user-b";

export type AppPhase =
  | "idle"
  | "streaming"
  | "awaiting_confirmation"
  | "confirming"
  | "error";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "confirmation";
  text: string;
  kind?: "assistant" | "notification";
  confirmation?: ConfirmationPayload;
  confirmationStatus?: "pending" | "confirmed" | "cancelled";
}

export interface ConfirmationPayload {
  action: string;
  order_id?: string;
  product_name?: string;
  quantity?: number;
  reason?: string;
  ticket_no?: string;
  current_status?: string;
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

export interface AgentCapability {
  id: string;
  index: string;
  title: string;
  description: string;
  samplePrompt: string;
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
