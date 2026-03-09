"""Domain model for trading signals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, getcontext
from typing import Any


getcontext().prec = 28


@dataclass(slots=True)
class Signal:
    """Immutable-like signal object used across layers."""

    pair: str
    mode: str
    timeframe: str
    direction: str
    entry: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    strength: str
    score: int
    risk_reward_ratio: Decimal
    reasons: list[str]
    indicators_snapshot: dict[str, Decimal | float | str | int | bool]
    version: str
    created_at: datetime

    def validate(self) -> None:
        """Validate signal invariants."""

        if self.score < 0 or self.score > 100:
            raise ValueError("score must be in range 0..100")
        if self.entry <= 0 or self.stop_loss <= 0 or self.take_profit <= 0:
            raise ValueError("prices must be positive")
        if self.risk_reward_ratio <= 0:
            raise ValueError("risk_reward_ratio must be positive")
        if not self.reasons:
            raise ValueError("reasons should not be empty")
        if self.mode not in {"SWING", "SCALP"}:
            raise ValueError("mode must be SWING or SCALP")

    def to_dict(self) -> dict[str, Any]:
        """Convert to a JSON-compatible dictionary."""

        return {
            "pair": self.pair,
            "mode": self.mode,
            "timeframe": self.timeframe,
            "direction": self.direction,
            "entry": str(self.entry),
            "stop_loss": str(self.stop_loss),
            "take_profit": str(self.take_profit),
            "strength": self.strength,
            "score": self.score,
            "risk_reward_ratio": str(self.risk_reward_ratio),
            "reasons": list(self.reasons),
            "indicators_snapshot": {
                k: (str(v) if isinstance(v, Decimal) else v)
                for k, v in self.indicators_snapshot.items()
            },
            "version": self.version,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Signal":
        """Rebuild signal from serialized payload."""

        snapshot: dict[str, Decimal | float | str | int | bool] = {}
        for key, value in payload.get("indicators_snapshot", {}).items():
            if isinstance(value, str):
                try:
                    snapshot[key] = Decimal(value)
                except Exception:
                    snapshot[key] = value
            else:
                snapshot[key] = value

        signal = cls(
            pair=payload["pair"],
            mode=payload["mode"],
            timeframe=payload["timeframe"],
            direction=payload["direction"],
            entry=Decimal(payload["entry"]),
            stop_loss=Decimal(payload["stop_loss"]),
            take_profit=Decimal(payload["take_profit"]),
            strength=payload["strength"],
            score=int(payload["score"]),
            risk_reward_ratio=Decimal(payload["risk_reward_ratio"]),
            reasons=list(payload["reasons"]),
            indicators_snapshot=snapshot,
            version=payload["version"],
            created_at=datetime.fromisoformat(payload["created_at"]),
        )
        signal.validate()
        return signal
