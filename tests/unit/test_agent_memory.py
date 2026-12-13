from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.context import RequestContext
from app.agent.graph import CompiledStateGraph, build_graph
from app.agent.memory import open_checkpointer
from app.agent.policies import POLICIES
from app.agent.prompts import SYSTEM_PROMPT
from tests.unit.test_agent_graph import ScriptedModel

context = RequestContext(user_id="user-a")


def say(
    graph: CompiledStateGraph, message: str, thread_id: str = "t-1"
) -> None:
    config = {"configurable": {"thread_id": thread_id}}
    graph.invoke(
        {"messages": [{"role": "user", "content": message}]}, config, context=context
    )


def prompt_texts(model: ScriptedModel, turn: int) -> list[str]:
    """Return the messages the model was given in the given turn, as plain text."""
    return [message.content for message in model.prompts_seen[turn]]


def test_second_turn_sees_the_first_turn(service) -> None:
    model = ScriptedModel(AIMessage(content="订单已签收"), AIMessage(content="好的"))
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    say(graph, "我的订单到哪了？")
    say(graph, "那另一个订单呢？")
    assert prompt_texts(model, 1) == [
        SYSTEM_PROMPT,
        "我的订单到哪了？",
        "订单已签收",
        "那另一个订单呢？",
    ]


def test_another_thread_starts_without_history(service) -> None:
    model = ScriptedModel(AIMessage(content="订单已签收"), AIMessage(content="好的"))
    graph = build_graph(service, model, checkpointer=InMemorySaver())
    say(graph, "我的订单到哪了？", thread_id="t-1")
    say(graph, "那另一个订单呢？", thread_id="t-2")
    assert prompt_texts(model, 1) == [SYSTEM_PROMPT, "那另一个订单呢？"]


def test_history_is_restored_from_the_checkpoint_file(service, tmp_path) -> None:
    path = tmp_path / "checkpoints.db"
    first_model = ScriptedModel(AIMessage(content="订单已签收"))
    with open_checkpointer(path) as checkpointer:
        graph = build_graph(service, first_model, checkpointer=checkpointer)
        say(graph, "我的订单到哪了？")

    # A new graph stands in for a program that was closed and opened again.
    second_model = ScriptedModel(AIMessage(content="好的"))
    with open_checkpointer(path) as checkpointer:
        graph = build_graph(service, second_model, checkpointer=checkpointer)
        say(graph, "那另一个订单呢？")
    assert prompt_texts(second_model, 0) == [
        SYSTEM_PROMPT,
        "我的订单到哪了？",
        "订单已签收",
        "那另一个订单呢？",
    ]


def test_policies_are_part_of_the_system_prompt() -> None:
    assert POLICIES in SYSTEM_PROMPT
