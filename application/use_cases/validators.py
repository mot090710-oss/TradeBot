"""Input validation helpers for use-cases."""

from __future__ import annotations

import re

from application.use_cases.errors import InvalidTickerError


_PAIR_PATTERN = re.compile(r"^[A-Z0-9]{2,15}/[A-Z0-9]{2,15}(:[A-Z0-9]{2,15})?$")
_OTC_PATTERN = re.compile(r"^[A-Z0-9]{3,15}-OTC$")


def normalize_pair(raw_value: str, max_len: int = 20) -> str:
    """Normalize and validate ticker format AAA/BBB or OTC symbols like EURUSD-OTC."""

    pair = raw_value.strip().upper()
    if len(pair) == 0 or len(pair) > max_len:
        raise InvalidTickerError("invalid_pair_length")
    # OTC symbols keep their dash — don't touch them
    if _OTC_PATTERN.match(pair):
        return pair
    pair = pair.replace("-", "/")
    if not _PAIR_PATTERN.match(pair):
        raise InvalidTickerError("invalid_pair_format")
    return pair
