import { expect, test } from "@playwright/test";

test("customer return is processed by operations and visible in notifications", async ({
  browser,
  page: customerPage,
}) => {
  await customerPage.goto("/");
  await customerPage.getByRole("button", { name: /演示客户 A/ }).click();
  await customerPage.getByRole("button", { name: "登录", exact: true }).click();
  await expect(customerPage).toHaveURL(/\/orders$/);
  await expect(customerPage.locator(".order-grid")).toBeVisible();

  const orderCard = customerPage.locator(".order-card").filter({
    hasText: "202600002",
  });
  await orderCard.getByRole("link", { name: /查看详情/ }).click();
  await expect(customerPage).toHaveURL(/\/orders\/202600002$/);
  await customerPage.getByRole("link", { name: "申请退货" }).click();
  await expect(customerPage).toHaveURL(/\/orders\/202600002\/return/);

  await expect(customerPage.getByText("可以申请退货")).toBeVisible();
  await customerPage.getByLabel("退货原因").fill("音质不符合预期");
  await customerPage
    .getByRole("button", { name: "提交退货申请" })
    .click();
  await customerPage
    .getByRole("dialog", { name: "确认提交退货申请" })
    .getByRole("button", { name: "确认提交" })
    .click();

  await expect(customerPage).toHaveURL(/\/returns\/[^/]+$/);
  const ticketNo = decodeURIComponent(
    new URL(customerPage.url()).pathname.split("/").filter(Boolean).pop() ?? "",
  );
  expect(ticketNo).toBeTruthy();

  const operatorContext = await browser.newContext({
    baseURL: new URL(customerPage.url()).origin,
  });
  const operatorPage = await operatorContext.newPage();
  try {
    await operatorPage.goto("/ops");
    await operatorPage.getByRole("button", { name: /演示客服/ }).click();
    await operatorPage
      .getByRole("button", { name: "登录", exact: true })
      .click();
    await expect(operatorPage).toHaveURL(/\/ops$/);
    await expect(operatorPage.locator(".ops-shell")).toBeVisible();

    const ticket = operatorPage.locator(".ops-ticket").filter({
      hasText: ticketNo,
    });
    await expect(ticket).toBeVisible();
    await ticket.click();
    await expect(operatorPage.locator(".ops-summary")).toBeVisible();

    await operatorPage.getByRole("button", { name: "认领工单" }).click();
    await expect(
      operatorPage.getByRole("button", { name: "审核通过" }),
    ).toBeEnabled();
    await operatorPage.getByRole("button", { name: "审核通过" }).click();

    await expect(
      operatorPage.getByRole("button", { name: "登记回寄物流" }),
    ).toBeVisible();
    await operatorPage
      .getByPlaceholder("承运商")
      .fill("顺丰");
    await operatorPage
      .getByPlaceholder("回寄运单号")
      .fill("SF-E2E-001");
    await operatorPage
      .getByRole("button", { name: "登记回寄物流" })
      .click();

    await operatorPage
      .getByRole("button", { name: "确认仓库签收" })
      .click();
    await operatorPage.getByRole("button", { name: "开始质检" }).click();
    await operatorPage
      .getByPlaceholder(/质检说明/)
      .fill("商品完好，符合退货条件");
    await operatorPage.getByRole("button", { name: "质检通过" }).click();
    await operatorPage
      .getByRole("button", { name: "发起本地退款" })
      .click();

    await expect(
      operatorPage.locator(".ops-summary-status .ops-status"),
    ).toHaveText("退款完成", { timeout: 30_000 });
  } finally {
    await operatorContext.close();
  }

  await customerPage.goto("/notifications");
  await expect(customerPage.getByRole("heading", { name: "通知中心" })).toBeVisible();
  await expect(
    customerPage.getByRole("heading", { name: "您的退货申请已经通过" }),
  ).toBeVisible();
  await expect(
    customerPage.getByRole("heading", { name: "退款已经完成" }),
  ).toBeVisible();

  await customerPage.goto(`/returns/${encodeURIComponent(ticketNo)}`);
  await expect(
    customerPage.locator(".customer-page-head .status-pill"),
  ).toHaveText("退款完成");
});
