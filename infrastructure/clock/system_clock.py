"""System clock implementation."""

from __future__ import annotations

from datetime import datetime, timezone

from domain.interfaces.clock import Clock


class SystemClock(Clock):
    """Uses current UTC time."""

    def now(self) -> datetime:
        return datetime.now(tz=timezone.utc)
