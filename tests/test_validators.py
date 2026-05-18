"""Tests for risk/validators.py — risk validation functions."""

import pytest
from core.models import Signal, TradeSide
from datetime import datetime, timezone
from risk.validators import validate_risk_reward, validate_stop_loss_distance, validate_take_profit_distance


def _make_signal(entry: float, sl: float, tp: float) -> Signal:
    return Signal(
        timestamp=datetime.now(timezone.utc),
        symbol="BTC/USDT:USDT",
        side=TradeSide.LONG,
        entry_price=entry,
        stop_loss=sl,
        take_profit=tp,
        strategy_name="test",
        strategy_version="v1",
    )


class TestValidateRiskReward:
    def test_passes_when_rr_above_threshold(self):
        signal = _make_signal(100.0, 98.0, 103.0)  # R:R = 1.5
        assert validate_risk_reward(signal) is True

    def test_passes_when_rr_exactly_threshold(self):
        signal = _make_signal(100.0, 98.0, 103.0)  # R:R = 1.5
        assert validate_risk_reward(signal) is True

    def test_rejects_when_rr_below_threshold(self):
        signal = _make_signal(100.0, 98.0, 102.5)  # R:R = 1.25
        assert validate_risk_reward(signal) is False

    def test_rejects_when_risk_distance_zero(self):
        signal = _make_signal(100.0, 100.0, 105.0)  # risk_distance = 0
        assert validate_risk_reward(signal) is False

    def test_short_signal_rr(self):
        signal = Signal(
            timestamp=datetime.now(timezone.utc),
            symbol="BTC/USDT:USDT",
            side=TradeSide.SHORT,
            entry_price=100.0,
            stop_loss=102.0,
            take_profit=97.0,
            strategy_name="test",
            strategy_version="v1",
        )
        assert validate_risk_reward(signal) is True  # R:R = 1.5


class TestValidateStopLossDistance:
    def test_true_when_entry_not_equal_sl(self):
        signal = _make_signal(100.0, 98.0, 103.0)
        assert validate_stop_loss_distance(signal) is True

    def test_false_when_entry_equals_sl(self):
        signal = _make_signal(100.0, 100.0, 103.0)
        assert validate_stop_loss_distance(signal) is False


class TestValidateTakeProfitDistance:
    def test_true_when_entry_not_equal_tp(self):
        signal = _make_signal(100.0, 98.0, 103.0)
        assert validate_take_profit_distance(signal) is True

    def test_false_when_entry_equals_tp(self):
        signal = _make_signal(100.0, 98.0, 100.0)
        assert validate_take_profit_distance(signal) is False
