import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getAppConfig,
  listOrders,
  loadDemoOrders,
  type OrderSummary,
} from "./customerApi";
import { OrdersPage } from "./OrdersPage";

vi.mock("./customerApi", () => ({
  getAppConfig: vi.fn(),
  listOrders: vi.fn(),
  loadDemoOrders: vi.fn(),
}));

const demoOrder: OrderSummary = {
  order_id: "DEMO-20260115-ABCD1234",
  status: "DELIVERED",
  ordered_at: "2026-01-14T12:00:00Z",
  item_count: 1,
  total_quantity: 1,
  items: [
    {
      order_item_id: "DEMO-20260115-ABCD1234-item-1",
      product_name: "演示商品",
      quantity: 1,
    },
  ],
};

function renderOrders() {
  render(
    <MemoryRouter initialEntries={["/orders"]}>
      <OrdersPage />
    </MemoryRouter>,
  );
}

describe("OrdersPage", () => {
  beforeEach(() => {
    vi.mocked(getAppConfig).mockResolvedValue({ demo_mode: true });
    vi.mocked(listOrders).mockResolvedValue([]);
  });

  it("loads demo orders from the empty state only when demo mode is on", async () => {
    vi.mocked(loadDemoOrders).mockResolvedValue([demoOrder]);

    renderOrders();

    expect(await screen.findByText("还没有订单")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "载入演示订单" }));

    expect(await screen.findByText(demoOrder.order_id)).toBeInTheDocument();
    expect(screen.getByText("1 笔订单")).toBeInTheDocument();
    expect(loadDemoOrders).toHaveBeenCalledTimes(1);
  });

  it("hides the demo action when demo mode is off", async () => {
    vi.mocked(getAppConfig).mockResolvedValue({ demo_mode: false });

    renderOrders();

    expect(await screen.findByText("还没有订单")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "载入演示订单" }),
    ).not.toBeInTheDocument();
  });

  it("shows an error and retries the order request", async () => {
    vi.mocked(listOrders)
      .mockRejectedValueOnce(new Error("订单服务暂时不可用"))
      .mockResolvedValueOnce([demoOrder]);

    renderOrders();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "订单服务暂时不可用",
    );
    fireEvent.click(screen.getByRole("button", { name: "重试" }));

    await waitFor(() => {
      expect(screen.getByText(demoOrder.order_id)).toBeInTheDocument();
    });
    expect(listOrders).toHaveBeenCalledTimes(2);
  });
});
