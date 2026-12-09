from datetime import timedelta

from app.db import SessionLocal
from app.models import Link, utcnow
from app.shortener import purge_expired


def test_create_and_redirect(client):
    created = client.post("/api/links", json={"url": "https://example.com/page"})
    assert created.status_code == 201
    body = created.json()
    assert body["short_url"].endswith("/" + body["code"])
    redirect = client.get("/" + body["code"])
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "https://example.com/page"


def test_create_rejects_bad_url(client):
    assert client.post("/api/links", json={"url": "http://localhost"}).status_code == 422


def test_unknown_code_is_404(client):
    assert client.get("/nope123").status_code == 404


def test_expired_link_is_410_and_purged(client):
    with SessionLocal() as db:
        db.add(
            Link(
                code="old1234",
                url="https://example.com",
                expires_at=utcnow() - timedelta(minutes=1),
            )
        )
        db.commit()
    assert client.get("/old1234").status_code == 410
    with SessionLocal() as db:
        assert purge_expired(db) == 1
    assert client.get("/old1234").status_code == 404


def test_links_expire_in_about_24_hours(client):
    body = client.post("/api/links", json={"url": "https://example.com"}).json()
    with SessionLocal() as db:
        link = db.get(Link, body["code"])
        delta = link.expires_at.replace(tzinfo=None) - link.created_at.replace(tzinfo=None)
        assert timedelta(hours=23, minutes=59) < delta < timedelta(hours=24, minutes=1)
