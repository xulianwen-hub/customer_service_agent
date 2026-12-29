import os
from pathlib import Path

from scripts.demo_preflight import CheckResult, overall_status, run_preflight


def make_frontend(project_root: Path) -> Path:
    frontend = project_root / "frontend"
    (frontend / "src").mkdir(parents=True)
    dist = frontend / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (dist / "index.html").write_text(
        """
        <link rel="icon" href="/favicon.svg">
        <script src="/assets/app.js"></script>
        """,
        encoding="utf-8",
    )
    return dist


def test_preflight_passes_for_a_complete_local_demo(tmp_path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    frontend_dist = make_frontend(tmp_path)

    results = run_preflight(
        tmp_path,
        api_key_configured=True,
        frontend_dist=frontend_dist,
        data_dir=data_dir,
        python_version=(3, 12),
        check_imports=False,
    )

    assert overall_status(results) == "ok"
    assert {result.name for result in results} >= {
        "Python version",
        "DeepSeek API key",
        "Frontend build",
        "Frontend assets",
        "Database backend",
    }


def test_preflight_reports_missing_key_and_frontend(tmp_path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    results = run_preflight(
        tmp_path,
        api_key_configured=False,
        data_dir=data_dir,
        python_version=(3, 11),
        check_imports=False,
    )

    errors = {result.name for result in results if result.status == "error"}
    assert {
        "Python version",
        "DeepSeek API key",
        "Frontend build",
    } <= errors
    assert overall_status(results) == "error"


def test_preflight_warns_when_the_frontend_build_is_stale(tmp_path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    frontend_dist = make_frontend(tmp_path)
    source = tmp_path / "frontend" / "src" / "App.tsx"
    source.write_text("export {}", encoding="utf-8")
    build_time = (frontend_dist / "index.html").stat().st_mtime_ns
    os.utime(source, ns=(build_time + 1_000_000_000, build_time + 1_000_000_000))

    results = run_preflight(
        tmp_path,
        api_key_configured=True,
        frontend_dist=frontend_dist,
        data_dir=data_dir,
        python_version=(3, 12),
        check_imports=False,
    )

    assert any(
        result.name == "Frontend freshness" and result.status == "warn"
        for result in results
    )
    assert overall_status(results) == "warn"


def test_overall_status_uses_the_most_severe_result() -> None:
    assert overall_status([]) == "ok"
    assert overall_status(
        [
            CheckResult("a", "warn", ""),
            CheckResult("b", "ok", ""),
        ]
    ) == "warn"
    assert overall_status(
        [
            CheckResult("a", "warn", ""),
            CheckResult("b", "error", ""),
        ]
    ) == "error"
