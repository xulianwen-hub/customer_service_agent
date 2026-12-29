"""Demo-only helpers, disabled unless DEMO_MODE is explicitly enabled."""

from fastapi import APIRouter, Request

from app.api.dependencies import UserId
from app.api.orders import get_service as get_commerce
from app.api.schemas import OrderListResponse, OrderSummaryResponse
from app.core.clock import SystemClock
from app.core.config import settings
from app.services.demo_orders import DemoOrderService
from app.services.exceptions import DemoModeDisabledError

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/orders", response_model=OrderListResponse)
def load_demo_orders(
    request: Request,
    user_id: UserId,
) -> OrderListResponse:
    if not settings.demo_mode:
        raise DemoModeDisabledError()
    commerce = get_commerce(request)
    DemoOrderService(
        commerce._session_factory,
        SystemClock(),
    ).ensure_orders(user_id=user_id)
    return OrderListResponse(
        orders=[
            OrderSummaryResponse.model_validate(order)
            for order in commerce.list_orders(user_id=user_id)
        ]
    )
