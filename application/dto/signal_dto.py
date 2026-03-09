"""Application DTO for transporting generated signals."""

from __future__ import annotations

from dataclasses import dataclass

from domain.models.signal import Signal


@dataclass(slots=True)
class SignalDTO:
    """Use-case response object."""

    signal: Signal
    signal_id: int | None = None
