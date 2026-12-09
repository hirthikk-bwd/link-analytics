import secrets
import string
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ClickHourly, Link, utcnow

ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def create_link(db: Session, url: str, ttl_hours: int, attempts: int = 5) -> Link:
    now = utcnow()
    for _ in range(attempts):
        link = Link(
            code=new_code(),
            url=url,
            created_at=now,
            expires_at=now + timedelta(hours=ttl_hours),
        )
        db.add(link)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            continue
        return link
    raise RuntimeError("could not allocate a unique code")


def get_link(db: Session, code: str) -> Link | None:
    return db.get(Link, code)


def purge_expired(db: Session) -> int:
    expired = [c for (c,) in db.query(Link.code).filter(Link.expires_at <= utcnow())]
    if not expired:
        return 0
    db.query(ClickHourly).filter(ClickHourly.code.in_(expired)).delete(synchronize_session=False)
    db.query(Link).filter(Link.code.in_(expired)).delete(synchronize_session=False)
    db.commit()
    return len(expired)
