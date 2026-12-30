import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import build_graph
from app.agent.model import make_runtime_model
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.config import router as config_router
from app.api.demo import router as demo_router
from app.api.integrations import router as integrations_router
from app.api.notifications import router as notifications_router
from app.api.ops import OperationsAPIError
from app.api.ops import router as ops_router
from app.api.ops_reliability import router as ops_reliability_router
from app.api.orders import router as orders_router
from app.api.returns import router as returns_router
from app.api.service import AgentChatService, ChatAPIError
from app.core.clock import SystemClock
from app.core.config import PROJECT_ROOT, settings
from app.db import SessionFactory
from app.integrations.sandbox_adapters import SandboxPaymentAdapter
from app.observability import MetricsRegistry
from app.security.principal import (
    PrincipalAuthenticationError,
    PrincipalAuthenticator,
    SignedPrincipalCodec,
)
from app.security.rate_limit import InMemoryRateLimiter, RateLimitExceeded
from app.security.redaction import redact_mapping
from app.services.auth import AuthError, AuthService
from app.services.exceptions import (
    AfterSalesConcurrentUpdateError,
    AfterSalesFactMissingError,
    AfterSalesNotFoundError,
    AfterSalesRejectedError,
    DemoDataUnavailableError,
    DemoModeDisabledError,
    IdempotencyConflictError,
    InvalidAfterSalesTransitionError,
    NotificationNotFoundError,
    OperatorCommandInProgressError,
    OperatorIdempotencyConflictError,
    OperatorNotFoundError,
    OperatorPermissionDeniedError,
    OrderItemNotFoundError,
    OrderNotFoundError,
    OutboxStateConflictError,
    RefundPreconditionError,
    ReturnCannotBeCancelledError,
    TicketAssignmentRequiredError,
)
from app.services.local_commerce import LocalCommerceService
from app.services.notifications import UserNotificationService
from app.services.operations import AfterSalesOperationsService
from app.services.outbox import OutboxWorker
from app.services.payment_callbacks import PaymentCallbackService
from app.services.reliability import OutboxRecoveryService

logger = logging.getLogger(__name__)


def create_app(
    *,
    chat_service: AgentChatService | None = None,
    model_factory: Callable[[], BaseChatModel] | None = None,
    commerce_factory: Callable[[], LocalCommerceService] | None = None,
    commerce_service: LocalCommerceService | None = None,
    operations_service: AfterSalesOperationsService | None = None,
    outbox_worker: OutboxWorker | None = None,
    payment_callback_service: PaymentCallbackService | None = None,
    outbox_recovery_service: OutboxRecoveryService | None = None,
    notification_service: UserNotificationService | None = None,
    principal_authenticator: PrincipalAuthenticator | None = None,
    auth_service: AuthService | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
    metrics_registry: MetricsRegistry | None = None,
    start_outbox_worker: bool = True,
    checkpoint_path: Path | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    """Create the web app, with injectable dependencies for tests."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        worker = outbox_worker
        callback = payment_callback_service
        recovery = outbox_recovery_service
        notification = notification_service
        worker_task: asyncio.Task | None = None
        settings.validate_runtime_security()
        signing_secret = settings.resolved_principal_signing_secret()
        token_codec = SignedPrincipalCodec(signing_secret)
        authenticator = principal_authenticator or PrincipalAuthenticator(
            mode=settings.auth_mode,
            signing_secret=signing_secret,
            local_tenant_id=settings.local_tenant_id,
        )
        limiter = rate_limiter or InMemoryRateLimiter(SystemClock())
        metrics = metrics_registry or MetricsRegistry()
        application.state.principal_authenticator = authenticator
        application.state.rate_limiter = limiter
        application.state.metrics_registry = metrics

        def build_auth_service(commerce: LocalCommerceService | None) -> AuthService:
            if auth_service is not None:
                return auth_service
            return AuthService(
                getattr(commerce, "_session_factory", SessionFactory),
                SystemClock(),
                token_codec,
                access_token_ttl_seconds=settings.access_token_ttl_seconds,
                refresh_token_ttl_days=settings.refresh_token_ttl_days,
                tenant_id=settings.local_tenant_id,
            )

        if chat_service is not None:
            application.state.chat_service = chat_service
            application.state.commerce_service = commerce_service
            application.state.operations_service = operations_service
            application.state.payment_callback_service = callback
            application.state.outbox_recovery_service = recovery
            application.state.auth_service = build_auth_service(commerce_service)
            application.state.notification_service = notification or (
                UserNotificationService(
                    getattr(commerce_service, "_session_factory", SessionFactory),
                    SystemClock(),
                )
            )
            if worker is not None and start_outbox_worker:
                worker_task = asyncio.create_task(_run_outbox_worker(worker))
            yield
            if worker_task is not None:
                worker_task.cancel()
                await asyncio.gather(worker_task, return_exceptions=True)
            return

        factory = model_factory or partial(make_runtime_model, streaming=True)
        path = checkpoint_path or settings.checkpoint_database_path
        path.parent.mkdir(parents=True, exist_ok=True)
        commerce = commerce_service
        if commerce is None:
            commerce = (
                commerce_factory()
                if commerce_factory is not None
                else LocalCommerceService(SessionFactory, SystemClock())
            )
        application.state.commerce_service = commerce
        application.state.auth_service = build_auth_service(commerce)
        application.state.operations_service = operations_service or (
            AfterSalesOperationsService(
                SessionFactory,
                SystemClock(),
            )
        )
        application.state.payment_callback_service = callback or (
            PaymentCallbackService(
                SessionFactory,
                SystemClock(),
                settings.payment_callback_secret,
            )
        )
        application.state.outbox_recovery_service = recovery or (
            OutboxRecoveryService(SessionFactory, SystemClock())
        )
        application.state.notification_service = notification or (
            UserNotificationService(
                getattr(commerce, "_session_factory", SessionFactory),
                SystemClock(),
            )
        )
        worker = worker or OutboxWorker(
            SessionFactory,
            SandboxPaymentAdapter(),
            SystemClock(),
        )
        if worker is not None and start_outbox_worker:
            worker_task = asyncio.create_task(_run_outbox_worker(worker))
        async with AsyncSqliteSaver.from_conn_string(str(path)) as checkpointer:
            await checkpointer.setup()
            graph = build_graph(commerce, factory(), checkpointer=checkpointer)
            application.state.chat_service = AgentChatService(graph)
            yield
        if worker_task is not None:
            worker_task.cancel()
            await asyncio.gather(worker_task, return_exceptions=True)

    app = FastAPI(title="ShopCare Agent", version="0.1.0", lifespan=lifespan)
    app.include_router(auth_router)
    app.include_router(config_router)
    app.include_router(chat_router)
    app.include_router(orders_router)
    app.include_router(returns_router)
    app.include_router(ops_router)
    app.include_router(ops_reliability_router)
    app.include_router(integrations_router)
    app.include_router(notifications_router)
    app.include_router(demo_router)

    @app.middleware("http")
    async def observe_request(request: Request, call_next):
        started = time.perf_counter()
        request_id = request.headers.get("X-Request-ID", "").strip()
        if not request_id or len(request_id) > 64:
            request_id = uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        duration = time.perf_counter() - started
        route = request.scope.get("route")
        metric_path = getattr(route, "path", request.url.path)
        metrics = getattr(app.state, "metrics_registry", None)
        if metrics is not None:
            metrics.record_http(
                method=request.method,
                path=metric_path,
                status_code=response.status_code,
                duration_seconds=duration,
            )
        response.headers["X-Request-ID"] = request_id
        logger.info(
            json.dumps(
                redact_mapping(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "method": request.method,
                        "path": metric_path,
                        "status": response.status_code,
                        "duration_ms": round(duration * 1000, 3),
                    }
                ),
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return response

    @app.exception_handler(ChatAPIError)
    async def handle_chat_error(_request: Request, error: ChatAPIError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.exception_handler(PrincipalAuthenticationError)
    async def handle_authentication_error(
        _request: Request, error: PrincipalAuthenticationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "authentication_required",
                    "message": str(error),
                }
            },
        )

    @app.exception_handler(AuthError)
    async def handle_auth_error(
        _request: Request, error: AuthError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                }
            },
        )

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(
        _request: Request, error: RateLimitExceeded
    ) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(error.retry_after_seconds)},
            content={
                "error": {
                    "code": "rate_limit_exceeded",
                    "message": "请求过于频繁，请稍后重试。",
                }
            },
        )

    @app.exception_handler(OperationsAPIError)
    async def handle_operations_api_error(
        _request: Request, error: OperationsAPIError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.exception_handler(OperatorNotFoundError)
    async def handle_invalid_operator(
        _request: Request, _error: OperatorNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "operator_not_authenticated",
                    "message": "未找到操作人员身份。",
                }
            },
        )

    @app.exception_handler(OperatorPermissionDeniedError)
    async def handle_operator_forbidden(
        _request: Request, error: OperatorPermissionDeniedError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "operator_permission_denied",
                    "message": str(error),
                }
            },
        )

    @app.exception_handler(AfterSalesNotFoundError)
    async def handle_return_not_found(
        _request: Request, _error: AfterSalesNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "return_not_found",
                    "message": "未找到该退货申请，或当前身份无权查看。",
                }
            },
        )

    @app.exception_handler(NotificationNotFoundError)
    async def handle_notification_not_found(
        _request: Request, _error: NotificationNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "notification_not_found",
                    "message": "未找到该通知，或当前用户无权访问。",
                }
            },
        )

    @app.exception_handler(OrderNotFoundError)
    async def handle_order_not_found(
        _request: Request, _error: OrderNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "order_not_found",
                    "message": "未找到该订单，或当前身份无权查看。",
                }
            },
        )

    @app.exception_handler(OrderItemNotFoundError)
    async def handle_order_item_not_found(
        _request: Request, _error: OrderItemNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "order_item_not_found",
                    "message": "未找到该订单商品，或当前身份无权查看。",
                }
            },
        )

    @app.exception_handler(IdempotencyConflictError)
    async def handle_idempotency_conflict(
        _request: Request, _error: IdempotencyConflictError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "idempotency_conflict",
                    "message": "同一个幂等键不能用于不同的请求内容。",
                }
            },
        )

    @app.exception_handler(AfterSalesRejectedError)
    async def handle_after_sales_rejected(
        _request: Request, error: AfterSalesRejectedError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "after_sales_rejected",
                    "message": error.eligibility.reason,
                }
            },
        )

    @app.exception_handler(ReturnCannotBeCancelledError)
    async def handle_return_cannot_be_cancelled(
        _request: Request, _error: ReturnCannotBeCancelledError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "return_cannot_be_cancelled",
                    "message": "当前退货申请状态不允许撤销。",
                }
            },
        )

    @app.exception_handler(DemoModeDisabledError)
    async def handle_demo_mode_disabled(
        _request: Request, _error: DemoModeDisabledError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "demo_mode_disabled",
                    "message": "当前环境未开放演示数据。",
                }
            },
        )

    @app.exception_handler(DemoDataUnavailableError)
    async def handle_demo_data_unavailable(
        _request: Request, _error: DemoDataUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "demo_data_unavailable",
                    "message": "演示数据暂不可用，请先初始化演示环境。",
                }
            },
        )

    async def handle_operation_conflict(
        _request: Request, error: Exception
    ) -> JSONResponse:
        code = getattr(error, "code", "OPERATION_CONFLICT").lower()
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": code,
                    "message": str(error),
                }
            },
        )

    for conflict_type in (
        AfterSalesConcurrentUpdateError,
        AfterSalesFactMissingError,
        InvalidAfterSalesTransitionError,
        OperatorCommandInProgressError,
        OperatorIdempotencyConflictError,
        OutboxStateConflictError,
        RefundPreconditionError,
        TicketAssignmentRequiredError,
    ):
        app.add_exception_handler(conflict_type, handle_operation_conflict)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics_endpoint(request: Request) -> str:
        registry = getattr(request.app.state, "metrics_registry", None)
        if registry is None:
            registry = MetricsRegistry()
        commerce = getattr(request.app.state, "commerce_service", None)
        session_factory = getattr(commerce, "_session_factory", None)
        return registry.render(session_factory=session_factory)

    frontend_path = frontend_dist or PROJECT_ROOT / "frontend" / "dist"
    if frontend_path.is_dir():
        index_file = frontend_path / "index.html"

        @app.get("/ops", include_in_schema=False)
        @app.get("/ops/{path:path}", include_in_schema=False)
        def operations_frontend(path: str = "") -> FileResponse:
            return FileResponse(index_file)

        @app.get("/orders", include_in_schema=False)
        @app.get("/orders/{path:path}", include_in_schema=False)
        @app.get("/returns", include_in_schema=False)
        @app.get("/returns/{path:path}", include_in_schema=False)
        @app.get("/notifications", include_in_schema=False)
        @app.get("/notifications/{path:path}", include_in_schema=False)
        @app.get("/assistant", include_in_schema=False)
        @app.get("/assistant/{path:path}", include_in_schema=False)
        def customer_frontend(path: str = "") -> FileResponse:
            return FileResponse(index_file)

        app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")

    return app


async def _run_outbox_worker(worker: OutboxWorker) -> None:
    interval = max(0.1, settings.outbox_poll_interval_seconds)
    while True:
        try:
            await asyncio.to_thread(worker.run_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Outbox worker iteration failed")
        await asyncio.sleep(interval)


app = create_app()
