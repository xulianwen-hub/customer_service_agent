import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)

from app.agent.confirmations import CANCELLED, CONFIRMED
from app.agent.context import RequestContext
from app.agent.graph import MAX_GRAPH_STEPS
from app.agent.model import ModelNotConfiguredError
from app.api.schemas import ChatResponse
from app.api.streaming import StreamEvent

logger = logging.getLogger(__name__)

MODEL_UNAVAILABLE_ERRORS = (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
    ModelNotConfiguredError,
)


class ChatAPIError(Exception):
    """An error that can be returned safely by the HTTP API."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class PreparedTurn:
    """Everything required to run one graph turn under the correct identity."""

    conversation_id: str
    config: dict[str, Any]
    context: RequestContext
    command: object


@dataclass(frozen=True, slots=True)
class ChatOutcome:
    """The stable result of a completed or paused graph turn."""

    conversation_id: str
    status: str
    reply: str
    confirmation: dict[str, Any] | None

    def response(self) -> ChatResponse:
        return ChatResponse(
            conversation_id=self.conversation_id,
            status=self.status,
            reply=self.reply,
            confirmation=self.confirmation,
        )


def as_text(content: object) -> str:
    """Convert LangChain message content to plain text."""
    if isinstance(content, str):
        return content
    if not isinstance(content, Sequence) or isinstance(content, (bytes, bytearray)):
        return ""
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def confirmation_from_state(state) -> dict | None:
    """Return the confirmation payload attached to a graph state, if any."""
    for task in state.tasks:
        for pending in task.interrupts:
            if isinstance(pending.value, dict):
                return pending.value
    return None


async def pending_confirmation(
    graph: CompiledStateGraph, config: dict
) -> dict | None:
    """Return the confirmation payload attached to a paused graph, if any."""
    return confirmation_from_state(await graph.aget_state(config))


def latest_reply(messages: Sequence[BaseMessage]) -> str:
    """Return a final response from the current user turn, never an older turn."""
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if not isinstance(message, AIMessage) or message.tool_calls:
            continue
        if text := as_text(message.content):
            return text
    return ""


def safe_error(error: Exception) -> ChatAPIError:
    """Translate internal exceptions into stable, non-sensitive API errors."""
    if isinstance(error, ChatAPIError):
        return error
    if isinstance(error, GraphRecursionError):
        return ChatAPIError(
            "agent_step_limit",
            "这一轮的处理步骤过多，请换个说法再试一次。",
            422,
        )
    if isinstance(error, MODEL_UNAVAILABLE_ERRORS):
        return ChatAPIError(
            "model_unavailable",
            "模型服务暂时不可用，请稍后重试。",
            503,
        )
    logger.exception("Unhandled agent API error", exc_info=error)
    return ChatAPIError("internal_error", "服务暂时无法处理该请求。", 500)


def split_stream_chunk(chunk: object) -> tuple[str, object]:
    """Normalize a LangGraph stream item into its mode and payload."""
    if isinstance(chunk, tuple):
        if len(chunk) >= 3 and isinstance(chunk[0], tuple):
            return str(chunk[-2]), chunk[-1]
        if len(chunk) == 2:
            return str(chunk[0]), chunk[1]
    raise ValueError(f"Unexpected graph stream item: {type(chunk).__name__}")


class AgentChatService:
    """Run one graph for HTTP callers while keeping conversations user-scoped."""

    def __init__(self, graph: CompiledStateGraph) -> None:
        self.graph = graph

    @staticmethod
    def _thread_id(user_id: str, conversation_id: str) -> str:
        return f"{user_id}:{conversation_id}"

    def _config(self, user_id: str, conversation_id: str) -> dict[str, Any]:
        return {
            "configurable": {
                "thread_id": self._thread_id(user_id, conversation_id)
            },
            "recursion_limit": MAX_GRAPH_STEPS,
        }

    async def prepare_message(
        self,
        *,
        user_id: str,
        message: str,
        conversation_id: str | None,
    ) -> PreparedTurn:
        """Validate a new message without letting it bypass a pending confirmation."""
        resolved_id = conversation_id or uuid4().hex
        config = self._config(user_id, resolved_id)
        if await pending_confirmation(self.graph, config) is not None:
            raise ChatAPIError(
                "confirmation_required",
                "当前会话正在等待确认，请先确认或取消待处理操作。",
                409,
            )
        return PreparedTurn(
            conversation_id=resolved_id,
            config=config,
            context=RequestContext(user_id=user_id),
            command={"messages": [{"role": "user", "content": message}]},
        )

    async def prepare_confirmation(
        self, *, user_id: str, conversation_id: str, answer: str
    ) -> PreparedTurn:
        """Validate that a graph is paused before resuming it with an answer."""
        config = self._config(user_id, conversation_id)
        if await pending_confirmation(self.graph, config) is None:
            raise ChatAPIError(
                "no_pending_confirmation",
                "当前会话没有等待确认的操作。",
                409,
            )
        resumed = CONFIRMED if answer == "confirm" else CANCELLED
        return PreparedTurn(
            conversation_id=conversation_id,
            config=config,
            context=RequestContext(user_id=user_id),
            command=Command(resume=resumed),
        )

    def _outcome(
        self,
        prepared: PreparedTurn,
        values: dict[str, Any],
        confirmation: dict[str, Any] | None,
    ) -> ChatOutcome:
        return ChatOutcome(
            conversation_id=prepared.conversation_id,
            status="awaiting_confirmation" if confirmation else "completed",
            reply=latest_reply(values.get("messages", [])),
            confirmation=confirmation,
        )

    async def complete(self, prepared: PreparedTurn) -> ChatOutcome:
        """Run a message or resume command and return its final state."""
        try:
            values = await self.graph.ainvoke(
                prepared.command,
                prepared.config,
                context=prepared.context,
            )
            confirmation = await pending_confirmation(
                self.graph, prepared.config
            )
            return self._outcome(prepared, values, confirmation)
        except Exception as error:
            raise safe_error(error) from error

    async def stream(self, prepared: PreparedTurn) -> AsyncIterator[StreamEvent]:
        """Stream model text, tool progress, confirmation and completion events."""
        yield StreamEvent(
            "session", {"conversation_id": prepared.conversation_id}
        )
        streamed_text = ""
        try:
            async for raw_chunk in self.graph.astream(
                prepared.command,
                prepared.config,
                stream_mode=["messages", "updates"],
                context=prepared.context,
            ):
                mode, payload = split_stream_chunk(raw_chunk)
                if mode == "messages":
                    message, _metadata = payload
                    if isinstance(message, AIMessageChunk):
                        text = as_text(message.content)
                        if text:
                            streamed_text += text
                            yield StreamEvent("token", {"text": text})
                    elif isinstance(message, AIMessage) and not message.tool_calls:
                        text = as_text(message.content)
                        if text and not streamed_text:
                            streamed_text = text
                            yield StreamEvent("token", {"text": text})
                elif mode == "updates" and isinstance(payload, dict):
                    for update in payload.values():
                        if not isinstance(update, dict):
                            continue
                        for message in update.get("messages", []):
                            if isinstance(message, AIMessage):
                                if message.tool_calls:
                                    # Text emitted before a tool call is progress narration,
                                    # not a final answer. Tell streaming clients to discard it.
                                    streamed_text = ""
                                    yield StreamEvent("assistant_reset", {})
                                for call in message.tool_calls:
                                    yield StreamEvent(
                                        "tool_start", {"tool": call["name"]}
                                    )
                            elif isinstance(message, ToolMessage):
                                yield StreamEvent(
                                    "tool_end", {"tool": message.name}
                                )

            state = await self.graph.aget_state(prepared.config)
            confirmation = confirmation_from_state(state)
            outcome = self._outcome(
                prepared, state.values, confirmation
            )
            if not streamed_text and outcome.reply:
                yield StreamEvent("token", {"text": outcome.reply})
            if outcome.confirmation is not None:
                yield StreamEvent("confirmation", outcome.confirmation)
            yield StreamEvent(
                "done",
                {
                    "conversation_id": outcome.conversation_id,
                    "status": outcome.status,
                },
            )
        except Exception as error:
            api_error = safe_error(error)
            yield StreamEvent(
                "error",
                {"code": api_error.code, "message": api_error.message},
            )
