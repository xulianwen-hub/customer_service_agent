import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { getUnreadCount } from "./customerApi";
import { CustomerNav } from "./CustomerNav";

vi.mock("./customerApi", () => ({
  getUnreadCount: vi.fn(),
}));

describe("CustomerNav", () => {
  it("shows the unread badge and refreshes when notifications change", async () => {
    vi.mocked(getUnreadCount)
      .mockResolvedValueOnce(2)
      .mockResolvedValueOnce(0);

    render(
      <MemoryRouter>
        <CustomerNav />
      </MemoryRouter>,
    );

    expect(await screen.findByLabelText("2 条未读通知")).toHaveTextContent("2");
    expect(screen.getByRole("link", { name: /订单/ })).toHaveAttribute(
      "href",
      "/orders",
    );

    await act(async () => {
      window.dispatchEvent(new Event("shopcare:notifications-changed"));
    });

    await waitFor(() => {
      expect(screen.queryByLabelText("2 条未读通知")).not.toBeInTheDocument();
    });
    expect(getUnreadCount).toHaveBeenCalledTimes(2);
  });
});
