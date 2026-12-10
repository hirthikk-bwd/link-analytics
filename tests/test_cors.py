
from fastapi.testclient import TestClient

from app.main import create_app, parse_origins

SITE = "https://link-analytics.hirthik-webdev.workers.dev"


def test_parse_origins_normalises():
    assert parse_origins(f' "{SITE}/" , http://localhost:5173/ ') == [SITE, "http://localhost:5173"]
    assert parse_origins("*") == ["*"]
    assert parse_origins("") == []


def test_trailing_slash_config_still_allows_site(monkeypatch):
    monkeypatch.setattr("app.config.settings.cors_origins", SITE + "/")
    c = TestClient(create_app())
    ok = c.get("/health", headers={"Origin": SITE})
    assert ok.headers.get("access-control-allow-origin") == SITE
    other = c.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
