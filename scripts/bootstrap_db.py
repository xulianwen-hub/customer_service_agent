"""Apply migrations and safely seed the demo dataset on a fresh database."""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.db import create_database_engine  # noqa: E402
from app.db_migrations import database_revision, upgrade_database  # noqa: E402
from app.models import (  # noqa: E402
    AfterSalesTicket,
    Operator,
    Order,
    Product,
    User,
)
from app.showcase_data import seed_showcase_data  # noqa: E402


@dataclass(frozen=True, slots=True)
class BootstrapSummary:
    revision: str | None
    seeded_demo_data: bool
    users: int
    operators: int
    orders: int


def _wait_for_schema(
    database_url: str,
    *,
    attempts: int,
    retry_seconds: float,
) -> None:
    total_attempts = max(1, attempts)
    for attempt in range(1, total_attempts + 1):
        try:
            upgrade_database(database_url)
            return
        except OperationalError:
            if attempt == total_attempts:
                raise
            time.sleep(max(0.0, retry_seconds))


def _has_existing_data(session: Session) -> bool:
    # Migration 0005 inserts a default tenant row, so tenant existence alone
    # does not mean the business database has been used.
    for model in (User, Operator, Product, Order, AfterSalesTicket):
        count = session.scalar(select(func.count()).select_from(model)) or 0
        if count:
            return True
    return False


def _count(session: Session, model: type[Any]) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def bootstrap_database(
    database_url: str | None = None,
    *,
    seed_demo: bool = False,
    attempts: int = 1,
    retry_seconds: float = 2.0,
) -> BootstrapSummary:
    """Upgrade the schema and seed only when the database has no business data."""
    url = database_url or settings.database_url
    _wait_for_schema(url, attempts=attempts, retry_seconds=retry_seconds)

    engine = create_database_engine(url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with session_factory() as session:
            existing_data = _has_existing_data(session)
        seeded = False
        if seed_demo and not existing_data:
            seed_showcase_data(session_factory)
            seeded = True
        with session_factory() as session:
            summary = BootstrapSummary(
                revision=database_revision(url),
                seeded_demo_data=seeded,
                users=_count(session, User),
                operators=_count(session, Operator),
                orders=_count(session, Order),
            )
    finally:
        engine.dispose()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate and optionally seed ShopCare")
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Seed demo data when the database contains no business data",
    )
    parser.add_argument(
        "--attempts",
        type=int,
        default=max(1, int(os.environ.get("DB_STARTUP_ATTEMPTS", "1"))),
    )
    parser.add_argument(
        "--retry-seconds",
        type=float,
        default=max(0.0, float(os.environ.get("DB_STARTUP_RETRY_SECONDS", "2"))),
    )
    args = parser.parse_args()
    summary = bootstrap_database(
        seed_demo=args.seed_demo,
        attempts=args.attempts,
        retry_seconds=args.retry_seconds,
    )
    print(
        "Database ready. "
        f"revision={summary.revision} "
        f"seeded_demo={summary.seeded_demo_data} "
        f"users={summary.users} operators={summary.operators} orders={summary.orders}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
