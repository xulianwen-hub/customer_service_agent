"""Container entrypoint: migrate, optionally seed, then serve one Uvicorn process."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from scripts.bootstrap_db import bootstrap_database  # noqa: E402


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    summary = bootstrap_database(
        seed_demo=_env_flag("SEED_DEMO_DATA", False),
        attempts=max(1, int(os.environ.get("DB_STARTUP_ATTEMPTS", "30"))),
        retry_seconds=max(0.0, float(os.environ.get("DB_STARTUP_RETRY_SECONDS", "2"))),
    )
    print(
        "Database ready. "
        f"revision={summary.revision} "
        f"seeded_demo={summary.seeded_demo_data} "
        f"users={summary.users} orders={summary.orders}"
    )

    args = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        os.environ.get("HOST", "0.0.0.0"),
        "--port",
        os.environ.get("PORT", "8000"),
        "--workers",
        "1",
        "--proxy-headers",
        "--forwarded-allow-ips",
        os.environ.get("FORWARDED_ALLOW_IPS", "*"),
        "--log-level",
        os.environ.get("LOG_LEVEL", "info"),
        "--timeout-graceful-shutdown",
        "20",
    ]
    os.execv(sys.executable, args)


if __name__ == "__main__":
    main()
