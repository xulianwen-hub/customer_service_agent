"""Talk to the customer service agent from the command line."""

import argparse
from collections.abc import Iterable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.agent.confirmations import CANCELLED, parse_answer
from app.agent.context import RequestContext
from app.agent.graph import MAX_GRAPH_STEPS, build_graph
from app.agent.memory import open_checkpointer
from app.core.clock import SystemClock
from app.core.config import settings
from app.db import SessionFactory
from app.services.local_commerce import LocalCommerceService

EXIT_WORDS = {"退出", "exit", "quit"}

_FIELD_LABELS = {
    "action": "操作",
    "order_id": "订单号",
    "product_name": "商品",
    "quantity": "数量",
    "reason": "原因",
    "question": "确认事项",
}
_ACTION_LABELS = {"create_return_ticket": "提交退货申请"}


def print_step(node: str, messages: Iterable[BaseMessage]) -> None:
    for message in messages:
        if isinstance(message, ToolMessage):
            print(f"[{node}] {message.name} 返回：\n{message.content}\n")
        elif isinstance(message, AIMessage) and message.tool_calls:
            calls = ", ".join(
                f"{call['name']}({call['args']})" for call in message.tool_calls
            )
            print(f"[{node}] 请求调用工具：{calls}\n")
        elif isinstance(message, AIMessage):
            print(f"客服：{message.content}")


def print_request(request: dict) -> None:
    """Show what the agent is waiting to have confirmed."""
    print("\n系统：客服请求你确认以下操作：")
    for key, value in request.items():
        if key == "action":
            value = _ACTION_LABELS.get(value, value)
        print(f"  {_FIELD_LABELS.get(key, key)}：{value}")
    print("请输入“是”或“否”。")


def waiting_request(graph: CompiledStateGraph, config: dict) -> dict | None:
    """Return the confirmation the graph is paused on, if there is one."""
    for task in graph.get_state(config).tasks:
        for pending in task.interrupts:
            return pending.value
    return None


def run(
    graph: CompiledStateGraph,
    command: object,
    config: dict,
    context: RequestContext,
    show_steps: bool,
) -> None:
    """Run the graph once with a message or an answer, and show what comes back."""
    try:
        if show_steps:
            for step in graph.stream(
                command, config, stream_mode="updates", context=context
            ):
                for node, update in step.items():
                    # A pause yields a special update that carries no messages.
                    if isinstance(update, dict) and "messages" in update:
                        print_step(node, update["messages"])
            return
        result = graph.invoke(command, config, context=context)
    except GraphRecursionError:
        print("系统：这一轮的处理步骤过多，已经停止。请换个说法再试一次。")
        return
    print(f"客服：{result['messages'][-1].content}")


def read_answer() -> str:
    """Read the customer's answer until it is a clear yes or no."""
    while True:
        try:
            answer = input("你：").strip()
        except EOFError:
            return CANCELLED
        parsed = parse_answer(answer)
        if parsed is not None:
            return parsed
        print("请输入“是”或“否”。")


def converse(
    graph: CompiledStateGraph,
    message: str,
    config: dict,
    context: RequestContext,
    show_steps: bool,
) -> None:
    """Handle one customer message, including any confirmation it leads to."""
    inputs = {"messages": [HumanMessage(content=message)]}
    run(graph, inputs, config, context, show_steps)
    while (request := waiting_request(graph, config)) is not None:
        print_request(request)
        run(graph, Command(resume=read_answer()), config, context, show_steps)


def main() -> None:
    parser = argparse.ArgumentParser(description="与客服 agent 对话")
    parser.add_argument(
        "message", nargs="?", help="只发送这一条消息然后退出；不提供时进入多轮对话"
    )
    parser.add_argument("--user", default="demo-user-a", help="用户编号")
    parser.add_argument("--thread", help="会话编号，默认为“用户编号:default”")
    parser.add_argument("--show-steps", action="store_true", help="显示每一步调用")
    args = parser.parse_args()

    thread_id = args.thread or f"{args.user}:default"
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": MAX_GRAPH_STEPS,
    }
    context = RequestContext(user_id=args.user)
    service = LocalCommerceService(SessionFactory, SystemClock())

    with open_checkpointer(settings.checkpoint_database_path) as checkpointer:
        graph = build_graph(service, checkpointer=checkpointer)
        if args.message:
            converse(graph, args.message, config, context, args.show_steps)
            return
        print(f"会话编号：{thread_id}。输入消息与客服对话，输入“退出”结束。")
        while True:
            try:
                message = input("你：").strip()
            except EOFError:
                break
            if not message:
                continue
            if message.lower() in EXIT_WORDS:
                break
            converse(graph, message, config, context, args.show_steps)
            print()


if __name__ == "__main__":
    main()
