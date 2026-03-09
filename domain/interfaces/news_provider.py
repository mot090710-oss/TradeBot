"""News provider interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class NewsItem:
    """Single news headline."""

    title: str
    url: str
    source: str
    published: str


class NewsProvider(Protocol):
    """Fetches relevant news for a given asset."""

    async def fetch_news(self, query: str, *, limit: int = 5) -> list[NewsItem]:
        """Return up to *limit* recent news items matching *query*."""
