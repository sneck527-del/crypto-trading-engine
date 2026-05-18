"""Tests for risk/position_sizer.py — position sizing calculations."""

import pytest
from risk.position_sizer import calculate_position_size, calculate_risk_amount, validate_position_size
from config.risk_constants import PER_TRADE_MAX_RISK_PCT


class TestCalculatePositionSize:
    def test_correct_calculation(self):
        equity = 10000.0
        entry = 50000.0
        sl = 49800.0
        risk_distance = abs(entry - sl)  # 200
        max_risk = equity * (PER_TRADE_MAX_RISK_PCT / 100)  # 200
        expected = max_risk / risk_distance  # 1.0
        assert calculate_position_size(entry, sl, equity) == pytest.approx(expected)

    def test_zero_risk_distance(self):
        result = calculate_position_size(50000.0, 50000.0, 10000.0)
        assert result == 0.0

    def test_small_risk_distance(self):
        result = calculate_position_size(50000.0, 49999.0, 10000.0)
        assert result > 0

    def test_different_equity(self):
        size_10k = calculate_position_size(50000.0, 49800.0, 10000.0)
        size_20k = calculate_position_size(50000.0, 49800.0, 20000.0)
        assert size_20k == pytest.approx(size_10k * 2)


class TestCalculateRiskAmount:
    def test_correct_calculation(self):
        risk_amount = calculate_risk_amount(50000.0, 49800.0, 1.0)
        assert risk_amount == pytest.approx(200.0)

    def test_zero_position_size(self):
        risk_amount = calculate_risk_amount(50000.0, 49800.0, 0.0)
        assert risk_amount == 0.0


class TestValidatePositionSize:
    def test_true_when_within_limit(self):
        result = validate_position_size(50000.0, 49800.0, 1.0, 10000.0)
        assert result is True

    def test_false_when_over_limit(self):
        # risk_amount = |50000-49999| * 500 = 500, max_risk = 10000 * 0.02 = 200
        result = validate_position_size(50000.0, 49999.0, 500.0, 10000.0)
        assert result is False
