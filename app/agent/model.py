from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI

from app.core.config import settings


class ModelNotConfiguredError(RuntimeError):
    """Raised when the runtime has no model credentials configured."""


class UnavailableChatModel(BaseChatModel):
    """Keep the application usable in demo mode when the model key is absent."""

    @property
    def _llm_type(self) -> str:
        return "shopcare-unavailable"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise ModelNotConfiguredError("DEEPSEEK_API_KEY is not configured")

    def bind_tools(
        self,
        tools: Any,
        **kwargs: Any,
    ) -> "UnavailableChatModel":
        return self


def make_model(*, streaming: bool = False) -> ChatOpenAI:
    """Create the chat model that powers the agent."""
    if not settings.deepseek_api_key:
        raise ModelNotConfiguredError(
            "DEEPSEEK_API_KEY is not set. Copy .env.example to .env and fill it in."
        )
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        streaming=streaming,
    )


def make_runtime_model(*, streaming: bool = False) -> BaseChatModel:
    """Return the configured model, or a graceful placeholder for manual demos."""
    if not settings.deepseek_api_key:
        return UnavailableChatModel()
    return make_model(streaming=streaming)
