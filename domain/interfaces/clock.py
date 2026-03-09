"""Clock abstraction for deterministic time operations."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Time provider contract."""

    def now(self) -> datetime:
        """Return current timezone-aware datetime."""
