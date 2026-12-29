from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.clock import FrozenClock
from app.db import Base, create_sqlite_engine
from app.models import AfterSalesTicket, OrderItem
from app.services.exceptions import OrderNotFoundError
from app.services.local_commerce import LocalCommerceService
from app.showcase_data import seed_showcase_data

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def make_service():
    engine = create_sqlite_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    seed_showcase_data(session_factory, now=NOW)
    service = LocalCommerceService(session_factory, FrozenClock(NOW))
    return engine, service


def check(service: LocalCommerceService, order_id: str):
    return service.check_return_eligibility(
        user_id="demo-user-a",
        order_id=order_id,
        order_item_id=f"{order_id}-item-1",
        quantity=1,
    )


def test_showcase_orders_cover_the_recording_scenarios() -> None:
    engine, service = make_service()
    try:
        assert [order.order_id for order in service.list_orders(user_id="demo-user-a")] == [
            "202600008",
            "202600006",
            "202600007",
            "202600003",
            "202600001",
            "202600002",
            "202600009",
            "202600004",
        ]
        assert service.get_order(
            user_id="demo-user-a", order_id="202600001"
        ).status == "SHIPPED"
        assert service.get_order(
            user_id="demo-user-a", order_id="202600002"
        ).status == "DELIVERED"

        stalled = service.get_logistics(
            user_id="demo-user-a", order_id="202600001"
        )
        assert stalled.current_status == "STALLED"
        assert stalled.events[0].location == "苏州转运中心"

        assert check(service, "202600002").eligible is True
        custom = check(service, "202600003")
        assert custom.eligible is False
        assert custom.code == "PRODUCT_NOT_RETURNABLE"
        expired = check(service, "202600004")
        assert expired.eligible is False
        assert expired.code == "RETURN_WINDOW_EXPIRED"
        expired_order = service.get_order(
            user_id="demo-user-a", order_id="202600004"
        )
        assert expired_order.items[0].sku_id == "SKU-SPEAKER-001"
        assert expired_order.items[0].product_name == "桌面蓝牙音响"
        assert expired_order.items[0].unit_price_cents == 34900
        recent = service.get_order(
            user_id="demo-user-a", order_id="202600006"
        )
        assert recent.items[0].product_name == "便携榨汁杯"
        assert check(service, "202600006").eligible is True
        custom_order = service.get_order(
            user_id="demo-user-a", order_id="202600003"
        )
        assert custom_order.items[0].product_name == "定制刻字保温杯"
    finally:
        engine.dispose()


def test_showcase_starts_without_tickets_and_keeps_users_isolated() -> None:
    engine, service = make_service()
    try:
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(AfterSalesTicket)) == 0
        assert [order.order_id for order in service.list_orders(user_id="demo-user-b")] == [
            "202600005",
            "202600010",
        ]
        with engine.connect() as connection:
            skus = list(connection.scalars(select(OrderItem.sku_id)))
        assert len(skus) == 10
        assert len(set(skus)) == len(skus)
        with pytest.raises(OrderNotFoundError):
            service.get_order(user_id="demo-user-a", order_id="202600005")
    finally:
        engine.dispose()
