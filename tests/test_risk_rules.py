"""Tests for SL/TP and risk rule validation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from application.use_cases.errors import RiskValidationError
from application.use_cases.risk_rules import (
    calculate_rr,
    stop_loss_percent,
    validate_risk_rules,
)


def test_rr_long_is_correct() -> None:
    rr = calculate_rr(Decimal("100"), Decimal("98"), Decimal("104"))
    assert rr == Decimal("2.00")


def test_rr_short_is_correct() -> None:
    rr = calculate_rr(Decimal("100"), Decimal("102"), Decimal("96"))
    assert rr == Decimal("2.00")


def test_stop_loss_percent() -> None:
    sl_pct = stop_loss_percent(Decimal("200"), Decimal("198"))
    assert sl_pct == Decimal("1.00")


def test_validate_risk_rules_rejects_small_sl() -> None:
    with pytest.raises(RiskValidationError):
        validate_risk_rules(
            entry=Decimal("100"),
            stop_loss=Decimal("99.8"),
            take_profit=Decimal("101"),
            atr=Decimal("1"),
            min_sl_pct=Decimal("0.5"),
            min_rr=Decimal("1.5"),
            min_atr_pct=Decimal("0.1"),
        )


def test_validate_risk_rules_rejects_small_rr() -> None:
    with pytest.raises(RiskValidationError):
        validate_risk_rules(
            entry=Decimal("100"),
            stop_loss=Decimal("99"),
            take_profit=Decimal("100.5"),
            atr=Decimal("1"),
            min_sl_pct=Decimal("0.5"),
            min_rr=Decimal("2"),
            min_atr_pct=Decimal("0.1"),
        )
