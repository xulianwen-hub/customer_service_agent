export interface OpsTicketSummary {
  ticket_no: string;
  order_id: string;
  customer_id: string;
  product_name: string;
  quantity: number;
  status: string;
  status_label: string;
  assigned_operator_id: string | null;
  assigned_operator_name: string | null;
  version_id: number;
  created_at: string;
  updated_at: string;
}

export interface OpsEvent {
  event_type: string;
  from_status: string | null;
  to_status: string;
  actor_type: string;
  actor_id: string;
  details: Record<string, unknown>;
  occurred_at: string;
}

export interface OpsNote {
  note_id: string;
  author_id: string;
  content: string;
  created_at: string;
}

export interface OpsTicketDetail extends OpsTicketSummary {
  reason: string;
  order_item_id: string;
  unit_price_cents: number;
  review: {
    decision: string;
    notes: string;
    reviewer_id: string;
    reviewed_at: string;
  } | null;
  shipment: {
    shipment_id: string;
    carrier: string;
    tracking_no: string;
    status: string;
    shipped_at: string | null;
    received_at: string | null;
  } | null;
  inspection: {
    inspection_id: string;
    result: string;
    notes: string;
    inspector_id: string;
    inspected_at: string;
  } | null;
  refund: {
    refund_id: string;
    amount_cents: number;
    currency: string;
    status: string;
    failure_code: string | null;
    failure_message: string | null;
    completed_at: string | null;
    attempts: Array<{
      attempt_id: string;
      attempt_number: number;
      status: string;
      provider_refund_id: string | null;
      failure_code: string | null;
      failure_message: string | null;
      idempotency_key: string;
      created_at: string;
      completed_at: string | null;
    }>;
  } | null;
  events: OpsEvent[];
  notes: OpsNote[];
}

export interface OpsCommandResult {
  operation: string;
  ticket_no: string;
  status: string;
  assigned_operator_id: string | null;
  ticket_version: number;
  entity_id: string | null;
  message: string;
}

export interface OpsOutboxEvent {
  event_id: string;
  event_type: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string | null;
  requeue_count: number;
  last_requeued_by: string | null;
  available_at: string;
  created_at: string;
}

export class OpsApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
  }
}

async function request<T>(
  path: string,
  operatorId: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  const accessToken = window.localStorage.getItem("shopcare-operator-token");
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  } else {
    headers.set("X-Operator-Id", operatorId);
  }
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...options,
    headers,
  });
  const payload = (await response.json().catch(() => null)) as
    | T
    | { error?: { code?: string; message?: string } }
    | null;
  if (!response.ok) {
    const error = payload as {
      error?: { code?: string; message?: string };
    } | null;
    throw new OpsApiError(
      error?.error?.message ?? `请求失败（${response.status}）`,
      response.status,
      error?.error?.code ?? "request_failed",
    );
  }
  return payload as T;
}

export async function listOpsTickets(
  operatorId: string,
  filters: {
    status: string;
    assignedToMe: boolean;
  },
): Promise<OpsTicketSummary[]> {
  const params = new URLSearchParams();
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.assignedToMe) {
    params.set("assigned_to_me", "true");
  }
  const queryString = params.toString();
  const query = queryString ? `?${queryString}` : "";
  const response = await request<{ tickets: OpsTicketSummary[] }>(
    `/api/ops/returns${query}`,
    operatorId,
  );
  return response.tickets;
}

export function getOpsTicket(
  operatorId: string,
  ticketNo: string,
): Promise<OpsTicketDetail> {
  return request<OpsTicketDetail>(
    `/api/ops/returns/${encodeURIComponent(ticketNo)}`,
    operatorId,
  );
}

export function runOpsCommand(
  operatorId: string,
  ticketNo: string,
  suffix: string,
  idempotencyKey: string,
  body?: Record<string, unknown>,
): Promise<OpsCommandResult> {
  return request<OpsCommandResult>(
    `/api/ops/returns/${encodeURIComponent(ticketNo)}/${suffix}`,
    operatorId,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: body ? JSON.stringify(body) : undefined,
    },
  );
}

export async function listDeadLetters(
  operatorId: string,
): Promise<OpsOutboxEvent[]> {
  const response = await request<{ events: OpsOutboxEvent[] }>(
    "/api/ops/reliability/outbox?status=DEAD_LETTER",
    operatorId,
  );
  return response.events;
}

export function requeueDeadLetter(
  operatorId: string,
  eventId: string,
): Promise<OpsOutboxEvent> {
  return request<OpsOutboxEvent>(
    `/api/ops/reliability/outbox/${encodeURIComponent(eventId)}/requeue`,
    operatorId,
    { method: "POST" },
  );
}
