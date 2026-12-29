from typing import Annotated

from fastapi import APIRouter, Path, Query, Request

from app.api.dependencies import UserId
from app.api.schemas import (
    LogisticsResponse,
    OrderDetailResponse,
    OrderListResponse,
    OrderSummaryResponse,
    ReturnEligibilityResponse,
)
from app.services.local_commerce import LocalCommerceService

router = APIRouter(prefix="/api/orders", tags=["orders"])

OrderId = Annotated[
    str,
    Path(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
]
OrderItemId = OrderId


def get_service(request: Request) -> LocalCommerceService:
    service = getattr(request.app.state, "commerce_service", None)
    if service is None:
        raise RuntimeError("Commerce service is not configured")
    return service


@router.get("", response_model=OrderListResponse)
def list_orders(
    request: Request,
    user_id: UserId,
) -> OrderListResponse:
    orders = get_service(request).list_orders(user_id=user_id)
    return OrderListResponse(
        orders=[OrderSummaryResponse.model_validate(order) for order in orders]
    )


@router.get(
    "/{order_id}/items/{order_item_id}/return-eligibility",
    response_model=ReturnEligibilityResponse,
)
def return_eligibility(
    request: Request,
    user_id: UserId,
    order_id: OrderId,
    order_item_id: OrderItemId,
    quantity: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> ReturnEligibilityResponse:
    eligibility = get_service(request).check_return_eligibility(
        user_id=user_id,
        order_id=order_id,
        order_item_id=order_item_id,
        quantity=quantity,
    )
    return ReturnEligibilityResponse.model_validate(eligibility)


@router.get("/{order_id}/logistics", response_model=LogisticsResponse)
def get_logistics(
    request: Request,
    user_id: UserId,
    order_id: OrderId,
) -> LogisticsResponse:
    logistics = get_service(request).get_logistics(
        user_id=user_id,
        order_id=order_id,
    )
    return LogisticsResponse.model_validate(logistics)


@router.get("/{order_id}", response_model=OrderDetailResponse)
def get_order(
    request: Request,
    user_id: UserId,
    order_id: OrderId,
) -> OrderDetailResponse:
    order = get_service(request).get_order(
        user_id=user_id,
        order_id=order_id,
    )
    return OrderDetailResponse.model_validate(order)
