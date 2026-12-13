from datetime import datetime, timedelta, timezone

from langchain_core.tools import BaseTool, tool
from langgraph.prebuilt.tool_node import ToolRuntime
from langgraph.types import interrupt

from app.agent.confirmations import CONFIRMED, ReturnRequest
from app.agent.context import RequestContext, current_user_id
from app.agent.state import AgentState
from app.schemas.commerce import OrderSummary
from app.services.exceptions import (
    AfterSalesRejectedError,
    OrderItemNotFoundError,
    OrderNotFoundError,
)
from app.services.fingerprint import build_return_fingerprint
from app.services.local_commerce import LocalCommerceService

_Runtime = ToolRuntime[RequestContext, AgentState]

_BEIJING_TIME = timezone(timedelta(hours=8))

_STATUS_LABELS = {
    "PAID": "已付款，待发货",
    "SHIPPED": "已发货，运输中",
    "DELIVERED": "已签收",
    "COMPLETED": "已完成",
    "CANCELLED": "已取消",
}


def _status_label(status: str) -> str:
    return _STATUS_LABELS.get(status, status)


def _format_time(value: datetime | None) -> str:
    if value is None:
        return "暂无"
    return value.astimezone(_BEIJING_TIME).strftime("%Y-%m-%d %H:%M")


def _money(cents: int) -> str:
    return f"{cents / 100:.2f} 元"


def _format_order_summary(order: OrderSummary) -> str:
    ordered_at = _format_time(order.ordered_at)
    status = _status_label(order.status)
    return (
        f"订单号 {order.order_id}：{status}，共 {order.total_quantity} 件商品，"
        f"下单时间 {ordered_at}"
    )


def build_tools(service: LocalCommerceService) -> list[BaseTool]:
    """Create the tools with which the agent can act on shopping data.

    Identity comes from the request context, never from the model. Read tools
    query directly; tools with side effects pause for the customer's confirmation.
    """

    @tool
    def list_orders(runtime: _Runtime) -> str:
        """查询当前用户的全部订单。用户没有给出订单号时，先调用这个工具。"""
        orders = service.list_orders(user_id=current_user_id(runtime))
        if not orders:
            return "当前用户没有订单。"
        return "\n".join(_format_order_summary(order) for order in orders)

    @tool
    def get_order(order_id: str, runtime: _Runtime) -> str:
        """按订单号查询订单的状态、时间、商品和金额。"""
        try:
            order = service.get_order(user_id=current_user_id(runtime), order_id=order_id)
        except OrderNotFoundError:
            return f"未找到订单 {order_id}。"
        lines = [
            f"订单号 {order.order_id}：{_status_label(order.status)}",
            f"下单时间：{_format_time(order.ordered_at)}",
            f"付款时间：{_format_time(order.paid_at)}",
            f"发货时间：{_format_time(order.shipped_at)}",
            f"签收时间：{_format_time(order.delivered_at)}",
            "商品：",
        ]
        lines.extend(
            f"  - 商品编号 {item.order_item_id}：{item.product_name} × {item.quantity}，"
            f"单价 {_money(item.unit_price_cents)}"
            for item in order.items
        )
        return "\n".join(lines)

    @tool
    def get_logistics(order_id: str, runtime: _Runtime) -> str:
        """按订单号查询包裹的物流状态和运输记录。"""
        try:
            logistics = service.get_logistics(
                user_id=current_user_id(runtime), order_id=order_id
            )
        except OrderNotFoundError:
            return f"未找到订单 {order_id}。"
        if not logistics.events:
            return f"订单 {order_id} 暂无物流记录。"
        lines = [
            f"订单 {order_id} 当前物流状态：{logistics.current_status}",
            "运输记录（由新到旧）：",
        ]
        lines.extend(
            f"  - {_format_time(event.occurred_at)} [{event.status}] "
            f"{event.description}（{event.location}）"
            for event in logistics.events
        )
        return "\n".join(lines)

    @tool
    def check_return_eligibility(
        order_id: str, order_item_id: str, quantity: int, runtime: _Runtime
    ) -> str:
        """检查一笔退货申请是否符合条件。办理退货时，请用户确认之前先调用这个工具。

        如果检查通过，而且用户已经给出退货原因，应直接调用 create_return_ticket；
        不要在文字里再次询问确认，确认由 create_return_ticket 的暂停环节完成。
        order_item_id 是订单里商品的编号，需要先调用 get_order，从它的返回内容中获得。
        """
        try:
            result = service.check_return_eligibility(
                user_id=current_user_id(runtime),
                order_id=order_id,
                order_item_id=order_item_id,
                quantity=quantity,
            )
        except OrderNotFoundError:
            return f"未找到订单 {order_id}。"
        except OrderItemNotFoundError:
            return f"订单 {order_id} 中没有这件商品。"
        if not result.eligible:
            return f"不符合退货条件：{result.reason}"
        return (
            f"符合退货条件。{result.reason}。最多还可退 {result.max_returnable_quantity} 件，"
            f"申请截止时间 {_format_time(result.deadline)}。"
        )

    @tool
    def create_return_ticket(
        order_id: str,
        order_item_id: str,
        quantity: int,
        reason: str,
        runtime: _Runtime,
    ) -> str:
        """提交退货申请并生成售后工单。调用后会暂停等待用户确认，用户确认后才会创建工单。

        只要订单、商品、数量和原因齐全且资格检查通过，就应立即调用本工具；
        不要在调用前用文字再次要求确认，本工具的中断就是确认环节。
        order_item_id 是订单里商品的编号，需要先调用 get_order，从它的返回内容中获得。
        """
        user_id = current_user_id(runtime)
        if not reason.strip():
            return "无法提交：退货原因不能为空，请先向用户询问退货原因。"
        try:
            eligibility = service.check_return_eligibility(
                user_id=user_id,
                order_id=order_id,
                order_item_id=order_item_id,
                quantity=quantity,
            )
            order = service.get_order(user_id=user_id, order_id=order_id)
        except OrderNotFoundError:
            return f"未找到订单 {order_id}。"
        except OrderItemNotFoundError:
            return f"订单 {order_id} 中没有这件商品。"
        if not eligibility.eligible:
            return f"无法申请退货：{eligibility.reason}"

        product_name = next(
            (item.product_name for item in order.items if item.order_item_id == order_item_id),
            order_item_id,
        )
        request = ReturnRequest(
            order_id=order_id,
            product_name=product_name,
            quantity=quantity,
            reason=reason.strip(),
        )
        # Nothing has been changed yet. The graph pauses here and continues only
        # when the caller resumes it with the customer's answer.
        if interrupt(request.as_payload()) != CONFIRMED:
            return "用户取消了这次退货申请，没有创建工单。"

        # The same application submitted twice resolves to the same key, so the
        # service returns the existing ticket instead of creating another one.
        fingerprint = build_return_fingerprint(
            user_id=user_id,
            order_id=order_id,
            order_item_id=order_item_id,
            quantity=quantity,
            reason=reason,
        )
        try:
            # The service checks eligibility again, in case something changed while we waited.
            ticket = service.create_return_ticket(
                user_id=user_id,
                order_id=order_id,
                order_item_id=order_item_id,
                quantity=quantity,
                reason=reason,
                idempotency_key=fingerprint,
                request_fingerprint=fingerprint,
            )
        except AfterSalesRejectedError as error:
            return f"无法申请退货：{error.eligibility.reason}"
        return f"退货申请已提交，工单号 {ticket.ticket_no}，状态：待审核。"

    @tool
    def transfer_to_human(reason: str, runtime: _Runtime) -> str:
        """为用户登记转人工申请。

        只有用户明确要求转人工，或问题确实超出处理范围时才调用。发现物流异常本身
        不等于用户要求转人工；应先说明可以转接，并询问用户是否需要。
        """
        configurable = runtime.config.get("configurable") or {}
        request = service.create_handoff(
            user_id=current_user_id(runtime),
            thread_id=configurable.get("thread_id", ""),
            reason=reason,
        )
        return f"已登记转人工申请，受理编号 {request.request_no}，人工客服会随后联系用户。"

    return [
        list_orders,
        get_order,
        get_logistics,
        check_return_eligibility,
        create_return_ticket,
        transfer_to_human,
    ]
