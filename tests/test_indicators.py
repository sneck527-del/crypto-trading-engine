"""Tests for strategy/indicators.py — pure pandas/numpy technical indicators."""

import numpy as np
import pandas as pd
import pytest

from strategy.indicators import (
    sma, ema, rsi, atr, bollinger_bands, keltner_channels,
    add_all_indicators, add_bollinger_bands, add_keltner_channels,
    add_rsi, add_atr, add_ema, add_volume_sma,
)


class TestSMA:
    def test_correct_length(self, sample_ohlcv_df):
        result = sma(sample_ohlcv_df["close"], 20)
        assert len(result) == len(sample_ohlcv_df)

    def test_nan_in_initial_window(self):
        series = pd.Series([1, 2, 3, 4, 5])
        result = sma(series, 3)
        assert result.iloc[:2].isna().all()
        assert not result.iloc[2:].isna().any()

    def test_known_values(self):
        series = pd.Series([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], dtype=float)
        result = sma(series, 3)
        assert result.iloc[2] == pytest.approx(2.0)
        assert result.iloc[3] == pytest.approx(3.0)


class TestEMA:
    def test_correct_length(self, sample_ohlcv_df):
        result = ema(sample_ohlcv_df["close"], 20)
        assert len(result) == len(sample_ohlcv_df)

    def test_first_value_equals_first_data_point(self):
        series = pd.Series([10, 20, 30, 40, 50], dtype=float)
        result = ema(series, 3)
        assert result.iloc[0] == pytest.approx(10.0)

    def test_exponential_decay(self):
        series = pd.Series([0, 100, 0, 100, 0], dtype=float)
        result = ema(series, 2)
        assert result.iloc[0] == pytest.approx(0.0)


class TestRSI:
    def test_range_0_to_100(self, sample_ohlcv_df):
        result = rsi(sample_ohlcv_df["close"], 14)
        valid = result.dropna()
        assert (valid >= 0).all() and (valid <= 100).all()

    def test_overbought_on_monotonic_rise(self):
        close = pd.Series(range(1, 30), dtype=float)
        result = rsi(close, 14)
        valid = result.dropna()
        assert valid.iloc[-1] > 70

    def test_oversold_on_monotonic_decline(self):
        close = pd.Series(range(30, 1, -1), dtype=float)
        result = rsi(close, 14)
        valid = result.dropna()
        assert valid.iloc[-1] < 30


class TestATR:
    def test_positive_values(self, sample_ohlcv_df):
        result = atr(sample_ohlcv_df["high"], sample_ohlcv_df["low"], sample_ohlcv_df["close"], 14)
        valid = result.dropna()
        assert (valid > 0).all()

    def test_zero_for_constant_price(self):
        price = pd.Series([100.0] * 30)
        result = atr(price, price, price, 14)
        valid = result.dropna()
        assert (valid == 0).all()


class TestBollingerBands:
    def test_upper_mid_lower_order(self, sample_ohlcv_df):
        result = bollinger_bands(sample_ohlcv_df["close"], 20, 2.0)
        valid = result.dropna()
        assert (valid["bb_upper"] >= valid["bb_mid"]).all()
        assert (valid["bb_mid"] >= valid["bb_lower"]).all()

    def test_bandwidth_positive(self, sample_ohlcv_df):
        result = bollinger_bands(sample_ohlcv_df["close"], 20, 2.0)
        valid = result.dropna()
        assert (valid["bb_bandwidth"] > 0).all()


class TestKeltnerChannels:
    def test_upper_mid_lower_order(self, sample_ohlcv_df):
        result = keltner_channels(
            sample_ohlcv_df["high"], sample_ohlcv_df["low"], sample_ohlcv_df["close"], 20, 1.5
        )
        valid = result.dropna()
        assert (valid["keltner_upper"] >= valid["keltner_mid"]).all()
        assert (valid["keltner_mid"] >= valid["keltner_lower"]).all()


class TestAddAllIndicators:
    def test_all_columns_present(self, sample_ohlcv_df):
        df = add_all_indicators(sample_ohlcv_df.copy())
        expected = ["bb_upper", "bb_mid", "bb_lower", "bb_bandwidth",
                     "keltner_upper", "keltner_mid", "keltner_lower",
                     "rsi", "atr", "ema_12", "ema_26", "volume_sma"]
        for col in expected:
            assert col in df.columns, f"Missing column: {col}"

    def test_individual_add_functions(self, sample_ohlcv_df):
        df = sample_ohlcv_df.copy()
        df = add_bollinger_bands(df)
        assert "bb_upper" in df.columns
        df = add_keltner_channels(df)
        assert "keltner_upper" in df.columns
        df = add_rsi(df)
        assert "rsi" in df.columns
        df = add_atr(df)
        assert "atr" in df.columns
        df = add_ema(df)
        assert "ema_12" in df.columns
        df = add_volume_sma(df)
        assert "volume_sma" in df.columns
