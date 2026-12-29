import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createReturn,
  getOrder,
  getReturnEligibility,
  type OrderDetail,
  type ReturnEligibility,
  type ReturnTicketDetail,
} from "./customerApi";
import { ReturnFormPage } from "./ReturnFormPage";

vi.mock("./customerApi", () => ({
  createReturn: vi.fn(),
  getOrder: vi.fn(),
  getReturnEligibility: vi.fn(),
}));

const order: OrderDetail = {
  order_id: "202600002",
  status: "DELIVERED",
  ordered_at: "2026-01-14T12:00:00Z",
  paid_at: "2026-01-14T12:03:00Z",
  shipped_at: "2026-01-14T18:00:00Z",
  delivered_at: "2026-01-15T09:00:00Z",
  items: [
    {
      order_item_id: "202600002-item-1",
      sku_id: "SKU-EAR-001",
      product_name: "降噪蓝牙耳机",
      quantity: 1,
      unit_price_cents: 19900,
      returned_quantity: 0,
    },
  ],
};

const eligibility: ReturnEligibility = {
  eligible: true,
  code: "ELIGIBLE",
  reason: "订单已签收且未超过申请期限。",
  max_returnable_quantity: 1,
  deadline: "2026-01-22T09:00:00Z",
};

const createdTicket = {
  ticket_no: "R-TEST-001",
} as ReturnTicketDetail;

function renderForm() {
  render(
    <MemoryRouter
      initialEntries={["/orders/202600002/return?item=202600002-item-1"]}
    >
      <Routes>
        <Route
          path="/orders/:orderId/return"
          element={<ReturnFormPage />}
        />
        <Route path="/orders/:orderId" element={<div>订单详情占位</div>} />
        <Route path="/returns/:ticketNo" element={<div>退货详情占位</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ReturnFormPage", () => {
  beforeEach(() => {
    vi.mocked(getOrder).mockResolvedValue(order);
    vi.mocked(getReturnEligibility).mockResolvedValue(eligibility);
    vi.mocked(createReturn).mockResolvedValue(createdTicket);
  });

  it("checks eligibility, requires a reason and submits after confirmation", async () => {
    const user = userEvent.setup();
    renderForm();

    expect(await screen.findByText("可以申请退货")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "提交退货申请" });
    expect(submit).toBeDisabled();

    await user.type(screen.getByLabelText("退货原因"), "音质不符合预期");
    expect(submit).toBeEnabled();
    await user.click(submit);

    const dialog = await screen.findByRole("dialog", {
      name: "确认提交退货申请",
    });
    await user.click(
      within(dialog).getByRole("button", { name: "确认提交" }),
    );

    expect(await screen.findByText("退货详情占位")).toBeInTheDocument();
    expect(getReturnEligibility).toHaveBeenCalledWith(
      "202600002",
      "202600002-item-1",
      1,
    );
    expect(createReturn).toHaveBeenCalledWith(
      {
        order_id: "202600002",
        order_item_id: "202600002-item-1",
        quantity: 1,
        reason: "音质不符合预期",
      },
      expect.any(String),
    );
  });

  it("reuses the idempotency key when retrying after a network error", async () => {
    const user = userEvent.setup();
    vi.mocked(createReturn)
      .mockRejectedValueOnce(new Error("网络异常，请重试"))
      .mockResolvedValueOnce(createdTicket);
    renderForm();

    await screen.findByText("可以申请退货");
    await user.type(screen.getByLabelText("退货原因"), "音质不符合预期");
    await user.click(
      screen.getByRole("button", { name: "提交退货申请" }),
    );
    await user.click(
      within(
        await screen.findByRole("dialog", {
          name: "确认提交退货申请",
        }),
      ).getByRole("button", { name: "确认提交" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "网络异常，请重试",
    );
    await user.click(
      screen.getByRole("button", { name: "提交退货申请" }),
    );
    await user.click(
      within(
        await screen.findByRole("dialog", {
          name: "确认提交退货申请",
        }),
      ).getByRole("button", { name: "确认提交" }),
    );

    expect(await screen.findByText("退货详情占位")).toBeInTheDocument();
    expect(createReturn).toHaveBeenCalledTimes(2);
    const firstKey = vi.mocked(createReturn).mock.calls[0][1];
    const secondKey = vi.mocked(createReturn).mock.calls[1][1];
    expect(secondKey).toBe(firstKey);
  });

  it("does not call the API when eligibility is rejected", async () => {
    vi.mocked(getReturnEligibility).mockResolvedValue({
      ...eligibility,
      eligible: false,
      code: "RETURN_WINDOW_CLOSED",
      reason: "已超过退货申请期限。",
    });

    renderForm();

    expect(await screen.findByText("当前无法申请退货")).toBeInTheDocument();
    expect(screen.getByText("已超过退货申请期限。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "提交退货申请" })).toBeDisabled();
    await waitFor(() => {
      expect(createReturn).not.toHaveBeenCalled();
    });
  });
});
