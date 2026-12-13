from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import build_graph
from app.agent.model import make_model
from app.api.chat import router as chat_router
from app.api.service import AgentChatService, ChatAPIError
from app.core.clock import SystemClock
from app.core.config import PROJECT_ROOT, settings
from app.db import SessionFactory
from app.services.local_commerce import LocalCommerceService


def create_app(
    *,
    chat_service: AgentChatService | None = None,
    model_factory: Callable[[], BaseChatModel] | None = None,
    commerce_factory: Callable[[], LocalCommerceService] | None = None,
    checkpoint_path: Path | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    """Create the web app, with injectable dependencies for tests."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if chat_service is not None:
            application.state.chat_service = chat_service
            yield
            return

        factory = model_factory or partial(make_model, streaming=True)
        path = checkpoint_path or settings.checkpoint_database_path
        path.parent.mkdir(parents=True, exist_ok=True)
        commerce = (
            commerce_factory()
            if commerce_factory is not None
            else LocalCommerceService(SessionFactory, SystemClock())
        )
        async with AsyncSqliteSaver.from_conn_string(str(path)) as checkpointer:
            await checkpointer.setup()
            graph = build_graph(commerce, factory(), checkpointer=checkpointer)
            application.state.chat_service = AgentChatService(graph)
            yield

    app = FastAPI(title="ShopCare Agent", version="0.1.0", lifespan=lifespan)
    app.include_router(chat_router)

    @app.exception_handler(ChatAPIError)
    async def handle_chat_error(_request: Request, error: ChatAPIError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    frontend_path = frontend_dist or PROJECT_ROOT / "frontend" / "dist"
    if frontend_path.is_dir():
        app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")

    return app


app = create_app()
