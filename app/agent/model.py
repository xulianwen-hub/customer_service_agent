from langchain_openai import ChatOpenAI

from app.core.config import settings


def make_model(*, streaming: bool = False) -> ChatOpenAI:
    """Create the chat model that powers the agent."""
    if not settings.deepseek_api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not set. Copy .env.example to .env and fill it in.")
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        streaming=streaming,
    )
