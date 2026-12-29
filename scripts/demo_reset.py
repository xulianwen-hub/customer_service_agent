"""Reset the local demo database and checkpoint state.

This command is intended for local presentations. It refuses to reset a
non-SQLite database and only removes the explicitly configured checkpoint files.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

_SCRIPT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_SCRIPT_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_PROJECT_ROOT))

from app.core.config import PROJECT_ROOT, settings  # noqa: E402
from app.db import Base, create_sqlite_engine  # noqa: E402
from app.db_migrations import upgrade_database  # noqa: E402
from app.models import AfterSalesTicket, HandoffRequest, Operator, Order, User  # noqa: E402
from app.showcase_data import seed_showcase_data  # noqa: E402

_CHECKPOINT_SUFFIXES = ("", "-wal", "-shm", "-journal")


@dataclass(frozen=True, slots=True)
class ResetSummary:
    database_path: Path
    checkpoint_path: Path
    users: int
    operators: int
    orders: int
    tickets: int
    handoffs: int
    checkpoint_cleared: bool


def _validate_target(path: Path, label: str) -> Path:
    resolved = path.expanduser().resolve(strict=False)
    if resolved == Path(resolved.anchor):
        raise ValueError(f"{label} must not be a filesystem root")
    if resolved.exists() and resolved.is_dir():
        raise ValueError(f"{label} must be a file path, not a directory")
    if resolved.suffix != ".db":
        raise ValueError(f"{label} must point to a SQLite .db file")
    return resolved


def reset_demo_state(
    database_path: Path,
    checkpoint_path: Path,
    *,
    now: datetime | None = None,
) -> ResetSummary:
    """Rebuild demo business data and remove the local checkpoint database."""
    database_file = _validate_target(database_path, "database path")
    checkpoint_file = _validate_target(checkpoint_path, "checkpoint path")
    if database_file == checkpoint_file:
        raise ValueError("database and checkpoint paths must be different files")

    database_file.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_file.parent.mkdir(parents=True, exist_ok=True)

    checkpoint_files = [
        checkpoint_file.with_name(f"{checkpoint_file.name}{suffix}")
        for suffix in _CHECKPOINT_SUFFIXES
    ]
    checkpoint_cleared = False
    for path in checkpoint_files:
        if path.exists():
            if path.is_dir():
                raise ValueError(f"checkpoint target must be a file: {path}")
            path.unlink()
            checkpoint_cleared = True

    engine = create_sqlite_engine(f"sqlite:///{database_file.as_posix()}")
    try:
        Base.metadata.drop_all(engine)
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    finally:
        engine.dispose()

    database_url = f"sqlite:///{database_file.as_posix()}"
    upgrade_database(database_url)
    engine = create_sqlite_engine(database_url)
    try:
        session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        seed_showcase_data(session_factory, now=now)

        with session_factory() as session:
            summary = ResetSummary(
                database_path=database_file,
                checkpoint_path=checkpoint_file,
                users=session.scalar(select(func.count()).select_from(User)) or 0,
                operators=session.scalar(select(func.count()).select_from(Operator))
                or 0,
                orders=session.scalar(select(func.count()).select_from(Order)) or 0,
                tickets=session.scalar(
                    select(func.count()).select_from(AfterSalesTicket)
                )
                or 0,
                handoffs=session.scalar(
                    select(func.count()).select_from(HandoffRequest)
                )
                or 0,
                checkpoint_cleared=checkpoint_cleared,
            )
        return summary
    finally:
        engine.dispose()


def configured_paths() -> tuple[Path, Path]:
    """Resolve the configured SQLite database and checkpoint paths."""
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise ValueError("demo reset requires a file-based SQLite database")
    database_path = Path(url.database)
    if not database_path.is_absolute():
        database_path = PROJECT_ROOT / database_path
    return database_path, settings.checkpoint_database_path


def main() -> int:
    try:
        database_path, checkpoint_path = configured_paths()
        summary = reset_demo_state(
            database_path,
            checkpoint_path,
            now=datetime.now(UTC),
        )
    except Exception as error:
        print(f"Demo reset failed: {error}")
        return 1

    checkpoint_status = "cleared" if summary.checkpoint_cleared else "already clean"
    print("Demo state reset successfully.")
    print(f"  Database:  {summary.database_path}")
    print(f"  Users:     {summary.users}")
    print(f"  Operators: {summary.operators}")
    print(f"  Orders:    {summary.orders}")
    print(f"  Tickets:   {summary.tickets}")
    print(f"  Handoffs:  {summary.handoffs}")
    print(f"  Checkpoint: {checkpoint_status}")
    print("  Recording orders:")
    print("    202600001  in transit, stalled logistics")
    print("    202600002  delivered, returnable")
    print("    202600003  custom insulated cup, not eligible")
    print("    202600004  delivered 12 days ago, return expired")
    print("    202600006  blender cup delivered, returnable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
