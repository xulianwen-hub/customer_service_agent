from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import sessionmaker

from app.db import create_sqlite_engine
from app.db_migrations import database_revision
from app.models import User
from scripts.demo_reset import reset_demo_state

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def test_reset_rebuilds_clean_business_data_and_removes_checkpoints(tmp_path) -> None:
    database_path = tmp_path / "shopcare.db"
    checkpoint_path = tmp_path / "checkpoints.db"
    unrelated_file = tmp_path / "keep-me.txt"
    unrelated_file.write_text("do not delete", encoding="utf-8")
    checkpoint_path.write_bytes(b"old checkpoint")
    (tmp_path / "checkpoints.db-wal").write_bytes(b"old wal")

    first = reset_demo_state(database_path, checkpoint_path, now=NOW)
    assert (first.users, first.orders, first.tickets, first.handoffs) == (2, 10, 0, 0)
    assert first.operators == 2
    assert first.checkpoint_cleared is True
    assert not checkpoint_path.exists()
    assert not (tmp_path / "checkpoints.db-wal").exists()
    assert unrelated_file.read_text(encoding="utf-8") == "do not delete"
    assert database_revision(f"sqlite:///{database_path.as_posix()}") == (
        "0006_user_notifications"
    )

    engine = create_sqlite_engine(f"sqlite:///{database_path.as_posix()}")
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        session.add(
            User(
                user_id="extra-user",
                display_name="Dirty demo data",
                created_at=NOW,
            )
        )
        session.commit()
    engine.dispose()

    second = reset_demo_state(database_path, checkpoint_path, now=NOW)
    assert (second.users, second.orders, second.tickets, second.handoffs) == (
        2,
        10,
        0,
        0,
    )
    assert second.checkpoint_cleared is False


def test_reset_refuses_overlapping_or_non_database_targets(tmp_path) -> None:
    target = tmp_path / "shopcare.db"
    with pytest.raises(ValueError, match="different files"):
        reset_demo_state(target, target, now=NOW)

    directory = tmp_path / "not-a-file.db"
    directory.mkdir()
    with pytest.raises(ValueError, match="not a directory"):
        reset_demo_state(directory, tmp_path / "checkpoints.db", now=NOW)

    with pytest.raises(ValueError, match="SQLite .db file"):
        reset_demo_state(tmp_path / "shopcare.txt", tmp_path / "checkpoints.db", now=NOW)
