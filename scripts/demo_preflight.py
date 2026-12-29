"""Validate the local demo environment before starting the server."""

from __future__ import annotations

import importlib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

_SCRIPT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_SCRIPT_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_PROJECT_ROOT))

from app.core.config import PROJECT_ROOT, settings  # noqa: E402

CheckStatus = Literal["ok", "warn", "error"]

_REQUIRED_MODULES = (
    "aiosqlite",
    "argon2",
    "email_validator",
    "fastapi",
    "langchain_openai",
    "langgraph",
    "pydantic_settings",
    "sqlalchemy",
    "uvicorn",
)
_LOCAL_REFERENCE = re.compile(r"""(?:src|href)=["'](/[^"']+)["']""")


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: CheckStatus
    detail: str


def _status_rank(status: CheckStatus) -> int:
    return {"ok": 0, "warn": 1, "error": 2}[status]


def _check_frontend(frontend_dist: Path) -> list[CheckResult]:
    index_file = frontend_dist / "index.html"
    if not index_file.is_file():
        return [
            CheckResult(
                "Frontend build",
                "error",
                "missing frontend/dist/index.html; run `npm run build` in frontend/",
            )
        ]

    results = [CheckResult("Frontend build", "ok", str(index_file))]
    html = index_file.read_text(encoding="utf-8")
    missing_assets = []
    for reference in _LOCAL_REFERENCE.findall(html):
        path = urlsplit(reference).path
        if path in {"", "/"}:
            continue
        candidate = frontend_dist / path.lstrip("/")
        if not candidate.is_file():
            missing_assets.append(path)
    if missing_assets:
        results.append(
            CheckResult(
                "Frontend assets",
                "error",
                f"missing referenced assets: {', '.join(sorted(missing_assets))}",
            )
        )
    else:
        results.append(CheckResult("Frontend assets", "ok", "all local references exist"))

    source_candidates = list((frontend_dist.parent / "src").rglob("*"))
    source_candidates.extend(
        path
        for path in (
            frontend_dist.parent / "index.html",
            frontend_dist.parent / "package.json",
        )
        if path.exists()
    )
    source_files = [path for path in source_candidates if path.is_file()]
    if source_files:
        newest_source = max(source_files, key=lambda path: path.stat().st_mtime)
        if newest_source.stat().st_mtime > index_file.stat().st_mtime:
            results.append(
                CheckResult(
                    "Frontend freshness",
                    "warn",
                    "frontend source is newer than the build; use -RebuildFrontend",
                )
            )
    return results


def run_preflight(
    project_root: Path = PROJECT_ROOT,
    *,
    api_key_configured: bool | None = None,
    frontend_dist: Path | None = None,
    data_dir: Path | None = None,
    database_url: str | None = None,
    checkpoint_path: Path | None = None,
    python_version: tuple[int, ...] | None = None,
    check_imports: bool = True,
) -> list[CheckResult]:
    """Return local demo readiness checks without contacting the model service."""
    project_root = project_root.resolve()
    api_key_configured = (
        bool(settings.deepseek_api_key)
        if api_key_configured is None
        else api_key_configured
    )
    frontend_dist = frontend_dist or project_root / "frontend" / "dist"
    data_dir = data_dir or project_root / "data"
    database_url = database_url or f"sqlite:///{(data_dir / 'shopcare.db').as_posix()}"
    checkpoint_path = checkpoint_path or data_dir / "checkpoints.db"
    python_version = python_version or tuple(sys.version_info[:3])

    results = [
        CheckResult(
            "Python version",
            "ok" if python_version >= (3, 12) else "error",
            ".".join(str(part) for part in python_version),
        )
    ]

    if check_imports:
        missing_modules = []
        for module_name in _REQUIRED_MODULES:
            try:
                importlib.import_module(module_name)
            except ImportError:
                missing_modules.append(module_name)
        results.append(
            CheckResult(
                "Python dependencies",
                "error" if missing_modules else "ok",
                (
                    f"missing: {', '.join(missing_modules)}"
                    if missing_modules
                    else "required packages import successfully"
                ),
            )
        )

    results.append(
        CheckResult(
            "DeepSeek API key",
            "ok" if api_key_configured else "error",
            (
                "configured"
                if api_key_configured
                else "missing; copy .env.example to .env and fill DEEPSEEK_API_KEY"
            ),
        )
    )
    results.extend(_check_frontend(frontend_dist))

    data_ok = data_dir.is_dir() and os.access(data_dir, os.W_OK)
    results.append(
        CheckResult(
            "Data directory",
            "ok" if data_ok else "error",
            f"{data_dir} is writable" if data_ok else f"{data_dir} is not writable",
        )
    )

    parsed_url = make_url(database_url)
    sqlite_file = parsed_url.get_backend_name() == "sqlite" and bool(
        parsed_url.database
    )
    results.append(
        CheckResult(
            "Database backend",
            "ok" if sqlite_file else "error",
            (
                str(parsed_url.database)
                if sqlite_file
                else "demo mode requires a file-based SQLite database"
            ),
        )
    )
    checkpoint_ok = checkpoint_path.suffix == ".db" and not checkpoint_path.is_dir()
    results.append(
        CheckResult(
            "Checkpoint path",
            "ok" if checkpoint_ok else "error",
            str(checkpoint_path),
        )
    )
    return results


def overall_status(results: list[CheckResult]) -> CheckStatus:
    return max((result.status for result in results), key=_status_rank, default="ok")


def main() -> int:
    results = run_preflight()
    for result in results:
        print(f"[{result.status.upper():5}] {result.name}: {result.detail}")
    status = overall_status(results)
    print(f"\nPreflight: {status.upper()}")
    return 1 if status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
