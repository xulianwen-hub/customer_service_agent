from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Checkpointer

from app.agent.context import RequestContext
from app.agent.model import make_model
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState
from app.agent.tools import build_tools
from app.services.local_commerce import LocalCommerceService

# One round of "call the model, then run tools" takes two steps.
MAX_GRAPH_STEPS = 12


def route_after_model(state: AgentState) -> str:
    """Continue to the tools when the model asked for them, otherwise finish."""
    last_message = state["messages"][-1]
    return "tools" if getattr(last_message, "tool_calls", None) else END


def build_graph(
    service: LocalCommerceService,
    model: BaseChatModel | None = None,
    checkpointer: Checkpointer | None = None,
) -> CompiledStateGraph:
    """Assemble a model-and-tool loop with optional persistent conversation state."""
    tools = build_tools(service)
    model = model if model is not None else make_model()
    model_with_tools = model.bind_tools(tools)

    def call_model(state: AgentState) -> dict:
        system_prompt = SYSTEM_PROMPT
        draft = state.get("return_draft")
        if draft:
            system_prompt += (
                "\n\n当前退货草稿（系统已保存，不要再次询问其中已有字段）：\n"
                f"订单号：{draft.get('order_id') or '待确认'}\n"
                f"订单商品编号：{draft.get('order_item_id') or '待确认'}\n"
                f"商品：{draft.get('product_name') or '待确认'}\n"
                f"数量：{draft.get('quantity') or '待确认'}\n"
                f"原因：{draft.get('reason') or '待用户提供'}"
            )
        response = model_with_tools.invoke(
            [SystemMessage(content=system_prompt), *state["messages"]]
        )
        return {"messages": [response]}

    builder = StateGraph(AgentState, context_schema=RequestContext)
    builder.add_node("agent", call_model)
    # A failing tool is a bug to surface, so tool errors are not hidden from the model.
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=False))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", route_after_model, ["tools", END])
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)
