from datetime import UTC, datetime
from hashlib import sha256
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.integrations.contracts import (
    ExternalOrder,
    ExternalOrderItem,
    ExternalRefundStatus,
    ExternalShipmentStatus,
    IntegrationIdempotencyConflictError,
    IntegrationRecordNotFoundError,
    RefundCommand,
    RefundReceipt,
    ReturnShipmentReceipt,
    ReturnShipmentRegistration,
    ReturnShipmentTracking,
    TrackingEvent,
)
from app.models import Order, OrderItem


class LocalOrderAdapter:
    """Read the local demo tables through the same contract as a real OMS."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _snapshot(order: Order, items: list[OrderItem]) -> ExternalOrder:
        return ExternalOrder(
            order_id=order.order_id,
            user_id=order.user_id,
            status=order.status,
            ordered_at=order.ordered_at,
            paid_at=order.paid_at,
            shipped_at=order.shipped_at,
            delivered_at=order.delivered_at,
            items=tuple(
                ExternalOrderItem(
                    order_item_id=item.order_item_id,
                    sku_id=item.sku_id,
                    product_name=item.product_name_snapshot,
                    quantity=item.quantity,
                    unit_price_cents=item.unit_price_cents,
                    returned_quantity=item.returned_quantity,
                )
                for item in items
            ),
        )

    def list_orders(self, *, user_id: str) -> list[ExternalOrder]:
        with self._session_factory() as session:
            orders = list(
                session.scalars(
                    select(Order)
                    .where(Order.user_id == user_id)
                    .order_by(Order.ordered_at.desc())
                )
            )
            snapshots = []
            for order in orders:
                items = list(
                    session.scalars(
                        select(OrderItem)
                        .where(OrderItem.order_id == order.order_id)
                        .order_by(OrderItem.order_item_id)
                    )
                )
                snapshots.append(self._snapshot(order, items))
            return snapshots

    def get_order(self, *, user_id: str, order_id: str) -> ExternalOrder:
        with self._session_factory() as session:
            order = session.scalar(
                select(Order).where(
                    Order.order_id == order_id,
                    Order.user_id == user_id,
                )
            )
            if order is None:
                raise IntegrationRecordNotFoundError(order_id)
            items = list(
                session.scalars(
                    select(OrderItem)
                    .where(OrderItem.order_id == order_id)
                    .order_by(OrderItem.order_item_id)
                )
            )
            return self._snapshot(order, items)


class LocalPaymentAdapter:
    """An idempotent in-process payment double; no real money can move."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._by_key: dict[str, tuple[RefundCommand, RefundReceipt]] = {}
        self._by_provider_id: dict[str, RefundReceipt] = {}

    @staticmethod
    def _provider_id(idempotency_key: str) -> str:
        digest = sha256(idempotency_key.encode("utf-8")).hexdigest()[:24]
        return f"local-refund-{digest}"

    def create_refund(self, command: RefundCommand) -> RefundReceipt:
        with self._lock:
            existing = self._by_key.get(command.idempotency_key)
            if existing is not None:
                original_command, receipt = existing
                if original_command != command:
                    raise IntegrationIdempotencyConflictError(command.idempotency_key)
                return receipt

            provider_refund_id = self._provider_id(command.idempotency_key)
            receipt = RefundReceipt(
                provider_refund_id=provider_refund_id,
                status=ExternalRefundStatus.SUCCEEDED,
            )
            self._by_key[command.idempotency_key] = (command, receipt)
            self._by_provider_id[provider_refund_id] = receipt
            return receipt

    def get_refund(self, *, provider_refund_id: str) -> RefundReceipt:
        with self._lock:
            try:
                return self._by_provider_id[provider_refund_id]
            except KeyError as error:
                raise IntegrationRecordNotFoundError(provider_refund_id) from error

    def get_refund_by_idempotency_key(
        self, *, idempotency_key: str
    ) -> RefundReceipt:
        with self._lock:
            try:
                return self._by_key[idempotency_key][1]
            except KeyError as error:
                raise IntegrationRecordNotFoundError(idempotency_key) from error


class LocalReturnLogisticsAdapter:
    """An in-process reverse-logistics double with idempotent registration."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._by_key: dict[
            str, tuple[ReturnShipmentRegistration, ReturnShipmentReceipt]
        ] = {}
        self._tracking: dict[tuple[str, str], ReturnShipmentTracking] = {}

    @staticmethod
    def _provider_id(idempotency_key: str) -> str:
        digest = sha256(idempotency_key.encode("utf-8")).hexdigest()[:20].upper()
        return f"LOCAL-SHIP-{digest}"

    def register_return_shipment(
        self, command: ReturnShipmentRegistration
    ) -> ReturnShipmentReceipt:
        with self._lock:
            existing = self._by_key.get(command.idempotency_key)
            if existing is not None:
                original_command, receipt = existing
                if original_command != command:
                    raise IntegrationIdempotencyConflictError(
                        command.idempotency_key
                    )
                return receipt

            provider_shipment_id = self._provider_id(command.idempotency_key)
            receipt = ReturnShipmentReceipt(
                provider_shipment_id=provider_shipment_id,
                carrier="LOCAL",
                tracking_no=provider_shipment_id,
                status=ExternalShipmentStatus.CREATED,
                created_at=datetime.now(UTC),
            )
            self._by_key[command.idempotency_key] = (command, receipt)
            self._tracking[(receipt.carrier, receipt.tracking_no)] = (
                ReturnShipmentTracking(
                    provider_shipment_id=receipt.provider_shipment_id,
                    carrier=receipt.carrier,
                    tracking_no=receipt.tracking_no,
                    status=receipt.status,
                    events=(
                        TrackingEvent(
                            status=receipt.status,
                            location="LOCAL",
                            description="Local return shipment registered",
                            occurred_at=receipt.created_at,
                        ),
                    ),
                )
            )
            return receipt

    def get_return_tracking(
        self, *, carrier: str, tracking_no: str
    ) -> ReturnShipmentTracking:
        with self._lock:
            try:
                return self._tracking[(carrier, tracking_no)]
            except KeyError as error:
                raise IntegrationRecordNotFoundError(
                    f"{carrier}:{tracking_no}"
                ) from error
