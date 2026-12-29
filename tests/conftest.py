from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FrozenClock
from app.db import Base, create_sqlite_engine
from app.models import Operator, Product, Tenant, User
from app.services.local_commerce import LocalCommerceService

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

engine = create_sqlite_engine("sqlite://")
TestSessionFactory = sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def session_factory() -> Iterator[sessionmaker[Session]]:
    with engine.begin() as connection:
        Base.metadata.drop_all(connection)
        Base.metadata.create_all(connection)
    yield TestSessionFactory
    with engine.begin() as connection:
        Base.metadata.drop_all(connection)


@pytest.fixture()
def clock() -> FrozenClock:
    return FrozenClock(NOW)


@pytest.fixture()
def service(
    session_factory: sessionmaker[Session], clock: FrozenClock
) -> LocalCommerceService:
    return LocalCommerceService(session_factory, clock)


@pytest.fixture()
def seed_base(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        session.add(
            Tenant(
                tenant_id="demo",
                display_name="Demo tenant",
                is_active=True,
                created_at=NOW,
            )
        )
        session.flush()
        session.add_all(
            [
                User(user_id="user-a", display_name="演示用户 A", created_at=NOW),
                User(user_id="user-b", display_name="演示用户 B", created_at=NOW),
                Operator(
                    operator_id="operator-1",
                    display_name="Demo agent",
                    role="AFTER_SALES_AGENT",
                    is_active=True,
                    created_at=NOW,
                ),
                Operator(
                    operator_id="operator-2",
                    display_name="Demo agent 2",
                    role="AFTER_SALES_AGENT",
                    is_active=True,
                    created_at=NOW,
                ),
                Operator(
                    operator_id="supervisor-1",
                    display_name="Demo supervisor",
                    role="SUPERVISOR",
                    is_active=True,
                    created_at=NOW,
                ),
                Product(
                    sku_id="SKU-EAR-001",
                    title="降噪蓝牙耳机",
                    category="数码",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-CUSTOM-001",
                    title="定制刻字耳机",
                    category="定制商品",
                    supports_7_day_return=False,
                    after_sales_window_days=7,
                    is_active=True,
                ),
            ]
        )
        session.commit()
