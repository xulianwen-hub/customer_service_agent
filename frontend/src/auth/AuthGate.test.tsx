import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthGate } from "./AuthGate";
import { AuthProvider } from "./AuthProvider";
import {
  loginWithPassword,
  refreshSession,
  subscribeSessionExpired,
  type AuthPayload,
} from "./authClient";

vi.mock("./authClient", () => ({
  refreshSession: vi.fn(),
  subscribeSessionExpired: vi.fn(),
  loginWithPassword: vi.fn(),
  registerCustomer: vi.fn(),
  logoutSession: vi.fn(),
}));

const authenticated: AuthPayload = {
  access_token: "test-access-token",
  token_type: "bearer",
  expires_in: 900,
  principal: {
    id: "demo-user-a",
    type: "USER",
    display_name: "用户 A",
    email: "demo-user-a@example.com",
    roles: [],
    tenant_id: "demo",
  },
};

function renderGate(portal: "user" | "operator" = "user") {
  render(
    <AuthProvider portal={portal}>
      <AuthGate portal={portal}>
        <div>受保护内容</div>
      </AuthGate>
    </AuthProvider>,
  );
}

describe("AuthGate", () => {
  beforeEach(() => {
    vi.mocked(subscribeSessionExpired).mockReturnValue(() => {});
  });

  it("shows the login screen when refresh fails and enters after login", async () => {
    vi.mocked(refreshSession).mockResolvedValue(null);
    vi.mocked(loginWithPassword).mockResolvedValue(authenticated);
    const user = userEvent.setup();

    renderGate();

    expect(
      await screen.findByRole("heading", { name: "登录安心售后" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("受保护内容")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /演示客户 A/ }));
    await user.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByText("受保护内容")).toBeInTheDocument();
    expect(loginWithPassword).toHaveBeenCalledWith(
      "user",
      "demo-user-a@example.com",
      "ShopCareDemo123!",
    );
  });

  it("restores an existing session before rendering protected content", async () => {
    vi.mocked(refreshSession).mockResolvedValue(authenticated);

    renderGate();

    expect(await screen.findByText("受保护内容")).toBeInTheDocument();
    expect(screen.queryByText("登录安心售后")).not.toBeInTheDocument();
  });

  it("uses the operator login screen for the operations portal", async () => {
    vi.mocked(refreshSession).mockResolvedValue(null);

    renderGate("operator");

    expect(
      await screen.findByRole("heading", { name: "售后运营登录" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /演示客服/ })).toBeInTheDocument();
  });
});
