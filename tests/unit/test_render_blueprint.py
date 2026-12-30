from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_render_blueprint_is_a_secure_public_demo() -> None:
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    service = blueprint["services"][0]
    database = blueprint["databases"][0]
    environment = {item["key"]: item for item in service["envVars"]}

    assert service["runtime"] == "docker"
    assert service["healthCheckPath"] == "/health"
    assert service["autoDeployTrigger"] == "checksPass"
    assert environment["APP_ENV"]["value"] == "production"
    assert environment["AUTH_MODE"]["value"] == "signed"
    assert environment["REFRESH_COOKIE_SECURE"]["value"] == "true"
    assert environment["PRINCIPAL_SIGNING_SECRET"]["generateValue"] is True
    assert environment["DATABASE_URL"]["fromDatabase"]["name"] == database["name"]
    assert environment["DATABASE_URL"]["fromDatabase"]["property"] == "connectionString"
    assert environment["DEMO_MODE"]["value"] == "true"
    assert environment["SEED_DEMO_DATA"]["value"] == "true"
    assert database["postgresMajorVersion"] == "16"
    assert database["ipAllowList"] == []
