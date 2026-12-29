import { describe, expect, it } from "vitest";

import {
  formatDateTime,
  formatMoney,
  logisticsStatusLabel,
  orderStatusLabel,
  refundStatusLabel,
  shipmentStatusLabel,
} from "./format";

describe("customer display formatting", () => {
  it("translates known statuses and keeps unknown values visible", () => {
    expect(orderStatusLabel("DELIVERED")).toBe("已签收");
    expect(orderStatusLabel("NEW_STATUS")).toBe("NEW_STATUS");
    expect(logisticsStatusLabel("STALLED")).toBe("物流停滞");
    expect(refundStatusLabel("SUCCEEDED")).toBe("退款完成");
    expect(shipmentStatusLabel("RECEIVED")).toBe("仓库已签收");
  });

  it("formats money, timestamps and empty values", () => {
    expect(formatMoney(19900)).toBe("¥199.00");
    expect(formatMoney(1050, "USD")).toBe("US$10.50");
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime("2026-01-15T12:00:00Z")).toContain("2026");
  });
});
