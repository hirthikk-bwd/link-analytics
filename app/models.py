from datetime import UTC, datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Link(Base):
    __tablename__ = "links"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    url: Mapped[str] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ClickHourly(Base):
    """Clicks per link, hour and referrer, written only by the worker."""

    __tablename__ = "click_hourly"
    __table_args__ = (
        UniqueConstraint("code", "hour", "referrer", name="uq_click_bucket"),
        Index("ix_click_code_hour", "code", "hour"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(16))
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    referrer: Mapped[str] = mapped_column(String(255), default="direct")
    clicks: Mapped[int] = mapped_column(Integer, default=0)
