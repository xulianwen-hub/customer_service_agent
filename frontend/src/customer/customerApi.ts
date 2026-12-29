import { authorizedFetch } from "../auth/authClient";

export interface OrderSummaryItem {
  order_item_id: string;
  product_name: string;
  quantity: number;
}

export interface OrderSummary {
  order_id: string;
  status: string;
  ordered_at: string;
  item_count: number;
  total_quantity: number;
  items: OrderSummaryItem[];
}

export interface OrderItem {
  order_item_id: string;
  sku_id: string;
  product_name: string;
  quantity: number;
  unit_price_cents: number;
  returned_quantity: number;
}

export interface OrderDetail {
  order_id: string;
  status: string;
  ordered_at: string;
  paid_at: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  items: OrderItem[];
}

export interface LogisticsEvent {
  status: string;
  location: string;
  description: string;
  occurred_at: string;
}

export interface LogisticsDetail {
  order_id: string;
  current_status: string;
  events: LogisticsEvent[];
}

export interface ReturnEligibility {
  eligible: boolean;
  code: string;
  reason: string;
  max_returnable_quantity: number;
  deadline: string | null;
}

export interface ReturnTicketSummary {
  ticket_no: string;
  order_id: string;
  product_name: string;
  quantity: number;
  status: string;
  status_label: string;
  next_action: string;
  can_cancel: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReturnShipment {
  carrier: string;
  tracking_no: string;
  status: string;
  shipped_at: string | null;
  received_at: string | null;
}

export interface ReturnRefund {
  amount_cents: number;
  currency: string;
  status: string;
  failure_reason: string | null;
  completed_at: string | null;
}

export interface ReturnTimelineEntry {
  status: string;
  label: string;
  occurred_at: string;
}

export interface ReturnTicketDetail extends ReturnTicketSummary {
  shipment: ReturnShipment | null;
  refund: ReturnRefund | null;
  timeline: ReturnTimelineEntry[];
}

export interface CustomerNotification {
  notification_id: string;
  notification_type: string;
  title: string;
  content: string;
  ticket_no: string | null;
  created_at: string;
  read_at: string | null;
}

export interface NotificationList {
  notifications: CustomerNotification[];
  unread_count: number;
}

export interface AppConfig {
  demo_mode: boolean;
}

export interface CreateReturnPayload {
  order_id: string;
  order_item_id: string;
  quantity: number;
  reason: string;
}

export class CustomerApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
    this.name = "CustomerApiError";
  }
}

interface ErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }
  const response = await authorizedFetch("user", path, {
    ...options,
    headers,
  });
  const payload = (await response.json().catch(() => null)) as
    | T
    | ErrorPayload
    | null;
  if (!response.ok) {
    const error = payload as ErrorPayload | null;
    throw new CustomerApiError(
      error?.error?.message ?? `请求失败（${response.status}）`,
      response.status,
      error?.error?.code ?? "request_failed",
    );
  }
  return payload as T;
}

export async function getAppConfig(): Promise<AppConfig> {
  return requestJson<AppConfig>("/api/config");
}

export async function loadDemoOrders(): Promise<OrderSummary[]> {
  const response = await requestJson<{ orders: OrderSummary[] }>(
    "/api/demo/orders",
    { method: "POST" },
  );
  return response.orders;
}

export async function listOrders(): Promise<OrderSummary[]> {
  const response = await requestJson<{ orders: OrderSummary[] }>("/api/orders");
  return response.orders;
}

export function getOrder(orderId: string): Promise<OrderDetail> {
  return requestJson<OrderDetail>(
    `/api/orders/${encodeURIComponent(orderId)}`,
  );
}

export function getOrderLogistics(orderId: string): Promise<LogisticsDetail> {
  return requestJson<LogisticsDetail>(
    `/api/orders/${encodeURIComponent(orderId)}/logistics`,
  );
}

export function getReturnEligibility(
  orderId: string,
  itemId: string,
  quantity: number,
): Promise<ReturnEligibility> {
  const params = new URLSearchParams({ quantity: String(quantity) });
  return requestJson<ReturnEligibility>(
    `/api/orders/${encodeURIComponent(orderId)}/items/${encodeURIComponent(itemId)}/return-eligibility?${params.toString()}`,
  );
}

export async function listReturns(): Promise<ReturnTicketSummary[]> {
  const response = await requestJson<{ tickets: ReturnTicketSummary[] }>(
    "/api/returns",
  );
  return response.tickets;
}

export function getReturn(ticketNo: string): Promise<ReturnTicketDetail> {
  return requestJson<ReturnTicketDetail>(
    `/api/returns/${encodeURIComponent(ticketNo)}`,
  );
}

export function createReturn(
  payload: CreateReturnPayload,
  idempotencyKey: string,
): Promise<ReturnTicketDetail> {
  return requestJson<ReturnTicketDetail>("/api/returns", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });
}

export function cancelReturn(ticketNo: string): Promise<ReturnTicketDetail> {
  return requestJson<ReturnTicketDetail>(
    `/api/returns/${encodeURIComponent(ticketNo)}/cancel`,
    { method: "POST" },
  );
}

export async function listNotifications(
  unreadOnly = false,
): Promise<NotificationList> {
  const params = new URLSearchParams({
    unread_only: String(unreadOnly),
    limit: "100",
  });
  return requestJson<NotificationList>(`/api/notifications?${params.toString()}`);
}

export async function getUnreadCount(): Promise<number> {
  const response = await requestJson<NotificationList>(
    "/api/notifications?unread_only=true&limit=1",
  );
  return response.unread_count;
}

export function markNotificationRead(
  notificationId: string,
): Promise<CustomerNotification> {
  return requestJson<CustomerNotification>(
    `/api/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "POST" },
  );
}
