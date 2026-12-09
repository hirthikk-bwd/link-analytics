
import time
from datetime import timedelta

from app.db import SessionLocal
from app.models import Link, utcnow
from app.worker import PurgeThread


def test_purge_thread_deletes_expired_links():
    with SessionLocal() as db:
        db.add(Link(code="dead123", url="https://example.com", expires_at=utcnow() - timedelta(1)))
        db.add(Link(code="live123", url="https://example.com", expires_at=utcnow() + timedelta(1)))
        db.commit()
    thread = PurgeThread(SessionLocal, interval_s=0.05)
    thread.start()
    deadline = time.time() + 3
    while time.time() < deadline:
        with SessionLocal() as db:
            if db.get(Link, "dead123") is None:
                break
        time.sleep(0.05)
    thread.stop()
    with SessionLocal() as db:
        assert db.get(Link, "dead123") is None
        assert db.get(Link, "live123") is not None
