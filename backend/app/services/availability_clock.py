"""Only restaurant scheduling uses this clock. Credentials and checkout TTLs use real time."""
from collections.abc import Callable
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import get_settings

IST = ZoneInfo("Asia/Kolkata")
clock: ContextVar[Callable[[], datetime] | None] = ContextVar("availability_clock", default=None)


def kolkata_now() -> datetime:
    source = clock.get()
    if source is None or get_settings().production:
        return datetime.now(IST)
    instant = source()
    if instant.utcoffset() is None:
        raise ValueError("Availability clock must supply a timezone-aware timestamp")
    return instant.astimezone(IST)
