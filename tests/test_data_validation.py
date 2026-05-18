"""Tests for data/validation.py — OHLCV data validation and cleaning."""

import numpy as np
import pandas as pd
import pytest
from data.validation import validate_ohlcv, ValidationResult


def _make_clean_df(n=100) -> pd.DataFrame:
    np.random.seed(42)
    dates = pd.date_range("2025-01-01", periods=n, freq="5min", tz="UTC")
    close = 100.0 + np.cumsum(np.random.randn(n) * 0.5)
    close = np.maximum(close, 1.0)
    high = close + np.abs(np.random.randn(n)) * 0.3
    low = close - np.abs(np.random.randn(n)) * 0.3
    low = np.minimum(low, high)
    open_ = close + np.random.randn(n) * 0.2
    open_ = np.clip(open_, low, high)
    volume = np.abs(np.random.randn(n)) * 1000 + 100
    df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=dates)
    df.index.name = "timestamp"
    return df


class TestValidateOhlcv:
    def test_passes_on_clean_data(self):
        df = _make_clean_df()
        result = validate_ohlcv(df)
        assert result.is_valid is True
        assert len(result.cleaned_df) == len(df)

    def test_detects_missing_columns(self):
        df = _make_clean_df().drop(columns=["close"])
        result = validate_ohlcv(df)
        assert result.is_valid is False
        assert any("Missing columns" in w for w in result.warnings)

    def test_fills_small_nan_counts(self):
        df = _make_clean_df()
        df.loc[df.index[5], "close"] = np.nan
        df.loc[df.index[10], "volume"] = np.nan
        result = validate_ohlcv(df)
        assert result.is_valid is True
        assert result.rows_filled > 0 or result.rows_removed > 0

    def test_rejects_large_nan_counts(self):
        df = _make_clean_df()
        df.loc[df.index[:20], "close"] = np.nan  # 20% NaN
        result = validate_ohlcv(df)
        assert result.is_valid is False

    def test_empty_dataframe(self):
        df = pd.DataFrame()
        result = validate_ohlcv(df)
        assert result.is_valid is False
        assert any("empty" in w.lower() for w in result.warnings)

    def test_ohlcv_integrity_warning(self):
        df = _make_clean_df()
        df.loc[df.index[0], "high"] = df.loc[df.index[0], "low"] - 10  # high < low
        result = validate_ohlcv(df)
        assert any("High" in w or "Low" in w for w in result.warnings)

    def test_gap_filling(self):
        df = _make_clean_df()
        idx = df.index.tolist()
        del idx[10:13]  # create a 15-min gap
        df = df.loc[idx]
        result = validate_ohlcv(df)
        if result.is_valid:
            assert result.rows_filled > 0
