"""Risk calculations and validation rules."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from application.use_cases.errors import RiskValidationError


HUNDRED = Decimal("100")


def _quantize(value: Decimal, places: str = "0.0001") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def stop_loss_percent(entry: Decimal, stop_loss: Decimal) -> Decimal:
    """Return SL distance in percent of entry."""

    if entry <= 0:
        raise RiskValidationError("Entry price must be positive.")
    pct = (abs(entry - stop_loss) / entry) * HUNDRED
    return _quantize(pct, "0.01")


def take_profit_percent(entry: Decimal, take_profit: Decimal) -> Decimal:
    """Return TP distance in percent of entry."""

    if entry <= 0:
        raise RiskValidationError("Entry price must be positive.")
    pct = (abs(take_profit - entry) / entry) * HUNDRED
    return _quantize(pct, "0.01")


def calculate_rr(entry: Decimal, stop_loss: Decimal, take_profit: Decimal) -> Decimal:
    """Return reward/risk ratio as decimal number."""

    risk = abs(entry - stop_loss)
    reward = abs(take_profit - entry)
    if risk <= 0:
        raise RiskValidationError("Risk distance must be positive.")
    rr = reward / risk
    return _quantize(rr, "0.01")


def calculate_position_size(
    *,
    balance: Decimal,
    risk_pct: Decimal,
    entry: Decimal,
    stop_loss: Decimal,
) -> Decimal:
    """Calculate position size in quote currency based on risk percentage of balance.

    Uses the formula: position_size = (balance * risk_pct / 100) / (|entry - SL| / entry)
    This ensures the maximum loss equals risk_pct% of the balance.
    """
    if balance <= 0:
        raise RiskValidationError("Баланс должен быть положительным.")
    if risk_pct <= 0 or risk_pct > Decimal("100"):
        raise RiskValidationError("Процент риска должен быть от 0 до 100.")
    if entry <= 0:
        raise RiskValidationError("Entry price must be positive.")

    sl_distance = abs(entry - stop_loss)
    if sl_distance <= 0:
        raise RiskValidationError("SL distance must be positive.")

    risk_amount = (balance * risk_pct) / HUNDRED
    sl_pct_dec = sl_distance / entry
    position_size = risk_amount / sl_pct_dec
    return _quantize(position_size, "0.01")


def calculate_atr_stop_loss(
    *,
    entry: Decimal,
    atr: Decimal,
    direction: str,
    multiplier: Decimal = Decimal("1.5"),
) -> Decimal:
    """Calculate dynamic stop-loss based on ATR volatility."""
    if atr <= 0:
        raise RiskValidationError("ATR must be positive.")
    distance = atr * multiplier
    if direction == "LONG":
        return _quantize(entry - distance)
    return _quantize(entry + distance)


def validate_risk_rules(
    *,
    entry: Decimal,
    stop_loss: Decimal,
    take_profit: Decimal,
    atr: Decimal,
    min_sl_pct: Decimal,
    min_rr: Decimal,
    min_atr_pct: Decimal,
) -> Decimal:
    """Validate SL/TP/ATR constraints and return RR value."""

    sl_pct = stop_loss_percent(entry, stop_loss)
    if sl_pct < min_sl_pct:
        raise RiskValidationError(
            f"Stop-loss distance {sl_pct}% меньше минимального порога {min_sl_pct}%."
        )

    rr = calculate_rr(entry, stop_loss, take_profit)
    if rr < min_rr:
        raise RiskValidationError(f"Risk/Reward {rr} ниже минимального {min_rr}.")

    atr_pct = (atr / entry) * HUNDRED if entry > 0 else Decimal("0")
    atr_pct = _quantize(atr_pct, "0.01")
    if atr_pct < min_atr_pct:
        raise RiskValidationError(
            f"ATR {atr_pct}% ниже порога волатильности {min_atr_pct}%."
        )
    return rr
