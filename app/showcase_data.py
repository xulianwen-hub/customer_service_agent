"""Realistic local data used by the interview-facing application.

Evaluation keeps its own deterministic fixtures in ``app.demo_data`` so changing
the locally displayed orders does not affect the 40-case evaluation baseline.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import LogisticsEvent, Operator, Order, OrderItem, Product, Tenant, User
from app.security.passwords import hash_password

DEMO_USER_A_EMAIL = "demo-user-a@example.com"
DEMO_USER_B_EMAIL = "demo-user-b@example.com"
DEMO_AGENT_EMAIL = "demo-agent@example.com"
DEMO_SUPERVISOR_EMAIL = "demo-supervisor@example.com"
DEMO_CUSTOMER_PASSWORD = "ShopCareDemo123!"
DEMO_AGENT_PASSWORD = "ShopCareAgent123!"
DEMO_SUPERVISOR_PASSWORD = "ShopCareSupervisor123!"


def _make_order(
    *,
    order_id: str,
    user_id: str,
    status: str,
    now: datetime,
    ordered_days_ago: int,
    shipped_days_ago: int | None,
    delivered_days_ago: int | None,
) -> Order:
    ordered_at = now - timedelta(days=ordered_days_ago)
    return Order(
        order_id=order_id,
        user_id=user_id,
        status=status,
        ordered_at=ordered_at,
        paid_at=ordered_at + timedelta(minutes=3),
        shipped_at=(
            now - timedelta(days=shipped_days_ago)
            if shipped_days_ago is not None
            else None
        ),
        delivered_at=(
            now - timedelta(days=delivered_days_ago)
            if delivered_days_ago is not None
            else None
        ),
        created_at=now,
        updated_at=now,
    )


def _make_item(
    order_id: str,
    sku_id: str,
    product_name: str,
    unit_price_cents: int,
) -> OrderItem:
    return OrderItem(
        order_item_id=f"{order_id}-item-1",
        order_id=order_id,
        sku_id=sku_id,
        product_name_snapshot=product_name,
        quantity=1,
        unit_price_cents=unit_price_cents,
        returned_quantity=0,
    )


def seed_showcase_data(
    session_factory: Callable[[], Session],
    *,
    now: datetime | None = None,
) -> None:
    """Populate the local application with realistic, scenario-ready orders."""
    if now is None:
        now = datetime.now(UTC)

    customer_password_hash = hash_password(DEMO_CUSTOMER_PASSWORD)
    agent_password_hash = hash_password(DEMO_AGENT_PASSWORD)
    supervisor_password_hash = hash_password(DEMO_SUPERVISOR_PASSWORD)

    with session_factory() as session:
        if session.get(Tenant, "demo") is None:
            session.add(
                Tenant(
                    tenant_id="demo",
                    display_name="演示商户",
                    is_active=True,
                    created_at=now,
                )
            )
            session.flush()
        session.add_all(
            [
                User(
                    user_id="demo-user-a",
                    display_name="用户 A",
                    email=DEMO_USER_A_EMAIL,
                    password_hash=customer_password_hash,
                    created_at=now,
                ),
                User(
                    user_id="demo-user-b",
                    display_name="用户 B",
                    email=DEMO_USER_B_EMAIL,
                    password_hash=customer_password_hash,
                    created_at=now,
                ),
                Operator(
                    operator_id="demo-operator-1",
                    display_name="演示客服",
                    email=DEMO_AGENT_EMAIL,
                    password_hash=agent_password_hash,
                    role="AFTER_SALES_AGENT",
                    is_active=True,
                    created_at=now,
                ),
                Operator(
                    operator_id="demo-supervisor",
                    display_name="演示主管",
                    email=DEMO_SUPERVISOR_EMAIL,
                    password_hash=supervisor_password_hash,
                    role="SUPERVISOR",
                    is_active=True,
                    created_at=now,
                ),
                Product(
                    sku_id="SKU-KEYBOARD-001",
                    title="机械键盘",
                    category="数码",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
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
                    title="定制刻字保温杯",
                    category="定制商品",
                    supports_7_day_return=False,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-BAND-001",
                    title="智能手环",
                    category="数码",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-SPEAKER-001",
                    title="桌面蓝牙音响",
                    category="影音",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-BLENDER-001",
                    title="便携榨汁杯",
                    category="小家电",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-BACKPACK-001",
                    title="轻量通勤双肩包",
                    category="箱包",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-FRYING-PAN-001",
                    title="不粘涂层炒锅",
                    category="厨具",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-BEDDING-001",
                    title="纯棉四件套",
                    category="家纺",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
                Product(
                    sku_id="SKU-PEN-001",
                    title="商务钢笔礼盒",
                    category="文具",
                    supports_7_day_return=True,
                    after_sales_window_days=7,
                    is_active=True,
                ),
            ]
        )
        session.flush()

        session.add_all(
            [
                _make_order(
                    order_id="202600001",
                    user_id="demo-user-a",
                    status="SHIPPED",
                    now=now,
                    ordered_days_ago=5,
                    shipped_days_ago=4,
                    delivered_days_ago=None,
                ),
                _make_order(
                    order_id="202600002",
                    user_id="demo-user-a",
                    status="DELIVERED",
                    now=now,
                    ordered_days_ago=6,
                    shipped_days_ago=4,
                    delivered_days_ago=2,
                ),
                _make_order(
                    order_id="202600003",
                    user_id="demo-user-a",
                    status="COMPLETED",
                    now=now,
                    ordered_days_ago=4,
                    shipped_days_ago=2,
                    delivered_days_ago=1,
                ),
                _make_order(
                    order_id="202600004",
                    user_id="demo-user-a",
                    status="COMPLETED",
                    now=now,
                    ordered_days_ago=20,
                    shipped_days_ago=16,
                    delivered_days_ago=12,
                ),
                _make_order(
                    order_id="202600005",
                    user_id="demo-user-b",
                    status="DELIVERED",
                    now=now,
                    ordered_days_ago=5,
                    shipped_days_ago=3,
                    delivered_days_ago=2,
                ),
                _make_order(
                    order_id="202600006",
                    user_id="demo-user-a",
                    status="DELIVERED",
                    now=now,
                    ordered_days_ago=2,
                    shipped_days_ago=1,
                    delivered_days_ago=1,
                ),
                _make_order(
                    order_id="202600007",
                    user_id="demo-user-a",
                    status="SHIPPED",
                    now=now,
                    ordered_days_ago=3,
                    shipped_days_ago=2,
                    delivered_days_ago=None,
                ),
                _make_order(
                    order_id="202600008",
                    user_id="demo-user-a",
                    status="PAID",
                    now=now,
                    ordered_days_ago=1,
                    shipped_days_ago=None,
                    delivered_days_ago=None,
                ),
                _make_order(
                    order_id="202600009",
                    user_id="demo-user-a",
                    status="COMPLETED",
                    now=now,
                    ordered_days_ago=7,
                    shipped_days_ago=5,
                    delivered_days_ago=3,
                ),
                _make_order(
                    order_id="202600010",
                    user_id="demo-user-b",
                    status="COMPLETED",
                    now=now,
                    ordered_days_ago=8,
                    shipped_days_ago=5,
                    delivered_days_ago=2,
                ),
            ]
        )
        session.flush()

        session.add_all(
            [
                _make_item("202600001", "SKU-KEYBOARD-001", "机械键盘", 32900),
                _make_item("202600002", "SKU-EAR-001", "降噪蓝牙耳机", 19900),
                _make_item("202600003", "SKU-CUSTOM-001", "定制刻字保温杯", 29900),
                _make_item("202600004", "SKU-SPEAKER-001", "桌面蓝牙音响", 34900),
                _make_item("202600005", "SKU-BAND-001", "智能手环", 25900),
                _make_item("202600006", "SKU-BLENDER-001", "便携榨汁杯", 16900),
                _make_item("202600007", "SKU-BACKPACK-001", "轻量通勤双肩包", 23900),
                _make_item("202600008", "SKU-FRYING-PAN-001", "不粘涂层炒锅", 21900),
                _make_item("202600009", "SKU-BEDDING-001", "纯棉四件套", 39900),
                _make_item("202600010", "SKU-PEN-001", "商务钢笔礼盒", 15900),
                LogisticsEvent(
                    event_id="event-202600001-shipped",
                    order_id="202600001",
                    status="SHIPPED",
                    location="上海分拨中心",
                    description="包裹已从商家发出",
                    occurred_at=now - timedelta(days=4),
                ),
                LogisticsEvent(
                    event_id="event-202600001-stalled",
                    order_id="202600001",
                    status="STALLED",
                    location="苏州转运中心",
                    description="物流超过 48 小时未更新",
                    occurred_at=now - timedelta(days=2),
                ),
                LogisticsEvent(
                    event_id="event-202600002-delivered",
                    order_id="202600002",
                    status="DELIVERED",
                    location="苏州",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=2),
                ),
                LogisticsEvent(
                    event_id="event-202600003-delivered",
                    order_id="202600003",
                    status="DELIVERED",
                    location="南京",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=1),
                ),
                LogisticsEvent(
                    event_id="event-202600004-delivered",
                    order_id="202600004",
                    status="DELIVERED",
                    location="杭州",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=12),
                ),
                LogisticsEvent(
                    event_id="event-202600005-delivered",
                    order_id="202600005",
                    status="DELIVERED",
                    location="无锡",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=2),
                ),
                LogisticsEvent(
                    event_id="event-202600006-delivered",
                    order_id="202600006",
                    status="DELIVERED",
                    location="苏州",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=1),
                ),
                LogisticsEvent(
                    event_id="event-202600007-transit",
                    order_id="202600007",
                    status="IN_TRANSIT",
                    location="杭州转运中心",
                    description="包裹运输中",
                    occurred_at=now - timedelta(days=1),
                ),
                LogisticsEvent(
                    event_id="event-202600009-delivered",
                    order_id="202600009",
                    status="DELIVERED",
                    location="上海",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=3),
                ),
                LogisticsEvent(
                    event_id="event-202600010-delivered",
                    order_id="202600010",
                    status="DELIVERED",
                    location="南京",
                    description="包裹已签收",
                    occurred_at=now - timedelta(days=2),
                ),
            ]
        )
        session.commit()
