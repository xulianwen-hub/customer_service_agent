const ORDER_STATUS_LABELS: Record<string, string> = {
  PAID: "已付款，待发货",
  SHIPPED: "已发货，运输中",
  DELIVERED: "已签收",
  COMPLETED: "已完成",
  CANCELLED: "已取消",
};

const LOGISTICS_STATUS_LABELS: Record<string, string> = {
  DELIVERED: "已签收",
  SHIPPED: "运输中",
  STALLED: "物流停滞",
  UNKNOWN: "暂无物流",
};

const REFUND_STATUS_LABELS: Record<string, string> = {
  PENDING: "等待退款",
  PROCESSING: "退款处理中",
  SUCCEEDED: "退款完成",
  COMPLETED: "退款完成",
  FAILED: "退款异常",
};

const SHIPMENT_STATUS_LABELS: Record<string, string> = {
  IN_TRANSIT: "回寄运输中",
  RECEIVED: "仓库已签收",
  SHIPPED: "已寄出",
};

export function orderStatusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status] ?? status;
}

export function logisticsStatusLabel(status: string): string {
  return LOGISTICS_STATUS_LABELS[status] ?? status;
}

export function refundStatusLabel(status: string): string {
  return REFUND_STATUS_LABELS[status] ?? status;
}

export function shipmentStatusLabel(status: string): string {
  return SHIPMENT_STATUS_LABELS[status] ?? status;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function formatShortDate(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function formatMoney(
  cents: number,
  currency: string = "CNY",
): string {
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
  }).format(cents / 100);
}
