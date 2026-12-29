from datetime import datetime, timedelta, timezone

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.prebuilt.tool_node import ToolRuntime
from langgraph.types import Command, interrupt

from app.agent.confirmations import CONFIRMED, CancelReturnRequest, ReturnRequest
from app.agent.context import RequestContext, current_user_id
from app.agent.state import AgentState
from app.schemas.commerce import OrderSummary
from app.services.exceptions import (
    AfterSalesConcurrentUpdateError,
    AfterSalesNotFoundError,
    AfterSalesRejectedError,
    OrderItemNotFoundError,
    OrderNotFoundError,
    ReturnCannotBeCancelledError,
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
    products = "；".join(
        f"{item.product_name} × {item.quantity}（商品编号 {item.order_item_id}）"
        for item in order.items
    )
    return (
        f"订单号 {order.order_id}：{status}，共 {order.total_quantity} 件商品，"
        f"下单时间 {ordered_at}，商品：{products}"
    )


def _format_return_ticket(ticket) -> str:
    return (
        f"退货工单 {ticket.ticket_no}，订单 {ticket.order_id}，"
        f"{ticket.product_name} × {ticket.quantity}，当前状态：{ticket.status_label}。"
        f"下一步：{ticket.next_action}"
    )


def _format_return_detail(ticket) -> str:
    lines = [_format_return_ticket(ticket)]
    if ticket.shipment is not None:
        shipment = ticket.shipment
        lines.append(
            f"回寄物流：{shipment.carrier}，运单号 {shipment.tracking_no}，"
            f"物流状态 {shipment.status}。"
        )
    if ticket.refund is not None:
        refund = ticket.refund
        amount = f"{refund.amount_cents / 100:.2f} {refund.currency}"
        line = f"退款：{amount}，状态 {refund.status}"
        if refund.failure_reason:
            line += f"，原因：{refund.failure_reason}"
        lines.append(line + "。")
    if ticket.timeline:
        lines.append("处理记录：")
        for entry in ticket.timeline:
            lines.append(f"- {_format_time(entry.occurred_at)} {entry.label}")
    return "\n".join(lines)


def _tool_command(
    runtime: _Runtime,
    content: str,
    *,
    return_draft: dict | None | object = ...,
) -> Command:
    tool_call_id = runtime.tool_call_id
    if not tool_call_id:
        raise RuntimeError("Tool call id is required for a state-updating tool")
    update: dict = {
        "messages": [
            ToolMessage(
                content=content,
                tool_call_id=tool_call_id,
            )
        ]
    }
    if return_draft is not ...:
        update["return_draft"] = return_draft
    return Command(update=update)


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
        """单独检查一笔退货申请是否符合条件，用于回答“能不能退”等资格咨询。

        完整退货办理应优先使用 prepare_return，由它统一保存草稿、检查资格、暂停确认并创建工单。
        只有历史消息中确实没有 order_item_id 时才调用 get_order。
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
    def prepare_return(
        runtime: _Runtime,
        order_id: str = "",
        order_item_id: str = "",
        quantity: int | None = None,
        reason: str = "",
    ) -> Command:
        """保存并推进当前用户的退货草稿；信息齐全时直接暂停并请求用户确认。

        退货申请优先使用本工具。已有草稿中的字段可以省略，不要重复查询订单或重复询问。
        只有草稿缺少订单商品编号时才调用 get_order；缺少原因时只询问原因。
        草稿完整后，本工具负责资格校验、确认暂停和确认后创建工单。
        """
        current = dict(runtime.state.get("return_draft") or {})
        if order_id.strip():
            current["order_id"] = order_id.strip()
        if order_item_id.strip():
            current["order_item_id"] = order_item_id.strip()
        if quantity is not None:
            current["quantity"] = quantity
        if reason.strip():
            current["reason"] = reason.strip()

        resolved_order_id = str(current.get("order_id", "")).strip()
        resolved_item_id = str(current.get("order_item_id", "")).strip()
        resolved_quantity = current.get("quantity")

        order = None
        if resolved_order_id:
            try:
                order = service.get_order(
                    user_id=current_user_id(runtime),
                    order_id=resolved_order_id,
                )
            except OrderNotFoundError:
                return _tool_command(
                    runtime,
                    f"未找到订单 {resolved_order_id}，退货草稿未保存。",
                    return_draft=None,
                )
            if not resolved_item_id and len(order.items) == 1:
                resolved_item_id = order.items[0].order_item_id
                current["order_item_id"] = resolved_item_id

        if not resolved_order_id or not resolved_item_id or resolved_quantity is None:
            missing = []
            if not resolved_order_id:
                missing.append("订单")
            if not resolved_item_id:
                missing.append("商品")
            if resolved_quantity is None:
                missing.append("数量")
            return _tool_command(
                runtime,
                f"退货草稿已保存，仍缺少：{'、'.join(missing)}。",
                return_draft=current or None,
            )

        try:
            eligibility = service.check_return_eligibility(
                user_id=current_user_id(runtime),
                order_id=resolved_order_id,
                order_item_id=resolved_item_id,
                quantity=resolved_quantity,
            )
        except OrderNotFoundError:
            return _tool_command(
                runtime,
                f"未找到订单 {resolved_order_id}。",
                return_draft=None,
            )
        except OrderItemNotFoundError:
            return _tool_command(
                runtime,
                f"订单 {resolved_order_id} 中没有该商品。",
                return_draft=None,
            )
        if not eligibility.eligible:
            return _tool_command(
                runtime,
                f"不符合退货条件：{eligibility.reason}",
                return_draft=None,
            )

        assert order is not None
        product_name = next(
            (
                item.product_name
                for item in order.items
                if item.order_item_id == resolved_item_id
            ),
            resolved_item_id,
        )
        draft = {
            "order_id": resolved_order_id,
            "order_item_id": resolved_item_id,
            "product_name": product_name,
            "quantity": resolved_quantity,
        }
        resolved_reason = str(current.get("reason", "")).strip()
        if not resolved_reason:
            draft["reason"] = ""
            return _tool_command(
                runtime,
                (
                    f"已核对订单 {resolved_order_id} 中的“{product_name} × "
                    f"{resolved_quantity}”符合退货条件，退货草稿已保存。"
                    "只需询问用户退货原因，不要再次询问商品或订单。"
                ),
                return_draft=draft,
            )
        draft["reason"] = resolved_reason

        request = ReturnRequest(
            order_id=resolved_order_id,
            product_name=product_name,
            quantity=resolved_quantity,
            reason=resolved_reason,
        )
        if interrupt(request.as_payload()) != CONFIRMED:
            return _tool_command(
                runtime,
                "用户取消了本次退货申请，没有创建工单。",
                return_draft=None,
            )

        fingerprint = build_return_fingerprint(
            user_id=current_user_id(runtime),
            order_id=resolved_order_id,
            order_item_id=resolved_item_id,
            quantity=resolved_quantity,
            reason=resolved_reason,
        )
        try:
            ticket = service.create_return_ticket(
                user_id=current_user_id(runtime),
                order_id=resolved_order_id,
                order_item_id=resolved_item_id,
                quantity=resolved_quantity,
                reason=resolved_reason,
                idempotency_key=fingerprint,
                request_fingerprint=fingerprint,
            )
        except AfterSalesRejectedError as error:
            return _tool_command(
                runtime,
                f"无法申请退货：{error.eligibility.reason}",
                return_draft=None,
            )
        return _tool_command(
            runtime,
            f"退货申请已提交，工单号 {ticket.ticket_no}，状态：待审核。",
            return_draft=None,
        )

    @tool
    def create_return_ticket(
        order_id: str,
        order_item_id: str,
        quantity: int,
        reason: str,
        runtime: _Runtime,
    ) -> str:
        """兼容的退货提交工具；完整退货申请应优先调用 prepare_return。

        仅在 prepare_return 不可用时使用。已有草稿和历史工具结果中的商品编号必须直接复用，
        不得在本轮重复调用 get_order，也不得在调用前用文字重复询问已知信息或原因。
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
    def get_return_status(runtime: _Runtime, ticket_no: str = "") -> str:
        """查询当前用户的退货进度、下一步操作、回寄物流和退款状态。

        用户没有给出工单号时传空字符串，工具会列出当前用户的全部退货申请。
        回答退货状态时必须使用本工具的查询结果，不能根据对话上下文猜测。
        """
        user_id = current_user_id(runtime)
        if ticket_no.strip():
            try:
                ticket = service.get_return_ticket(
                    user_id=user_id,
                    ticket_no=ticket_no.strip(),
                )
            except AfterSalesNotFoundError:
                return f"未找到退货工单 {ticket_no.strip()}，请核对工单号。"
            return _format_return_detail(ticket)

        tickets = service.list_return_tickets(user_id=user_id)
        if not tickets:
            return "当前用户没有退货申请。"
        return "\n".join(_format_return_ticket(ticket) for ticket in tickets)

    @tool
    def cancel_return_ticket(ticket_no: str, runtime: _Runtime) -> str:
        """撤销当前用户的一条尚未进入回寄流程的退货申请。

        只有用户明确要求撤销时才调用。调用后会暂停并请求用户确认，
        用户确认前不得把撤销量或撤销结果告诉用户。撤销不可恢复。
        """
        user_id = current_user_id(runtime)
        try:
            ticket = service.get_return_ticket(
                user_id=user_id,
                ticket_no=ticket_no.strip(),
            )
        except AfterSalesNotFoundError:
            return f"未找到退货工单 {ticket_no.strip()}，请核对工单号。"
        if ticket.status == "CANCELLED":
            return f"退货工单 {ticket.ticket_no} 已经撤销，无需重复操作。"
        if not ticket.can_cancel:
            return (
                f"退货工单 {ticket.ticket_no} 当前为“{ticket.status_label}”，"
                "已不能撤销。"
            )

        request = CancelReturnRequest(
            ticket_no=ticket.ticket_no,
            order_id=ticket.order_id,
            product_name=ticket.product_name,
            quantity=ticket.quantity,
            current_status=ticket.status_label,
        )
        if interrupt(request.as_payload()) != CONFIRMED:
            return "用户取消了本次撤销操作，退货申请保持不变。"

        try:
            service.cancel_return_ticket(
                user_id=user_id,
                ticket_no=ticket_no,
            )
        except ReturnCannotBeCancelledError as error:
            return f"无法撤销：工单状态已经变为 {error.status}。"
        except AfterSalesConcurrentUpdateError:
            return "退货状态刚刚发生变化，请先重新查询后再决定是否撤销。"
        return f"退货工单 {ticket.ticket_no} 已撤销。"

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
        prepare_return,
        create_return_ticket,
        get_return_status,
        cancel_return_ticket,
        transfer_to_human,
    ]
