"""Shared test fixtures for the Crypto Trading & Evolution Engine test suite."""

import numpy as np
import pandas as pd
import pytest
from datetime import datetime, timezone, timedelta

from core.models import Signal, Trade, TradeSide, TradeStatus, Position


@pytest.fixture
def sample_ohlcv_df():
    """500-candle synthetic OHLCV DataFrame with timestamp index.
    Deterministic random walk seeded for reproducibility."""
    np.random.seed(42)
    n = 500
    dates = pd.date_range("2025-01-01", periods=n, freq="5min", tz="UTC")
    close = 100.0 + np.cumsum(np.random.randn(n) * 0.5)
    close = np.maximum(close, 1.0)
    high = close + np.abs(np.random.randn(n)) * 0.3
    low = close - np.abs(np.random.randn(n)) * 0.3
    low = np.minimum(low, high)
    open_ = close + np.random.randn(n) * 0.2
    open_ = np.clip(open_, low, high)
    volume = np.abs(np.random.randn(n)) * 1000 + 100

    df = pd.DataFrame({
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }, index=dates)
    df.index.name = "timestamp"
    return df


@pytest.fixture
def sample_ohlcv_with_indicators(sample_ohlcv_df):
    """Same DataFrame with all indicators pre-computed."""
    from strategy.indicators import add_all_indicators
    return add_all_indicators(sample_ohlcv_df.copy())


@pytest.fixture
def btc_signal_long():
    """A valid LONG Signal for BTC/USDT:USDT with R:R = 1.5."""
    return Signal(
        timestamp=datetime.now(timezone.utc),
        symbol="BTC/USDT:USDT",
        side=TradeSide.LONG,
        entry_price=50000.0,
        stop_loss=49700.0,
        take_profit=50450.0,
        strategy_name="VolatilityBreakout",
        strategy_version="v1",
        indicator_values={"rsi": 55, "atr": 200.0, "bb_bandwidth": 0.03},
        reasoning="Test LONG signal",
    )


@pytest.fixture
def btc_signal_short():
    """A valid SHORT Signal for BTC/USDT:USDT with R:R = 1.5."""
    return Signal(
        timestamp=datetime.now(timezone.utc),
        symbol="BTC/USDT:USDT",
        side=TradeSide.SHORT,
        entry_price=50000.0,
        stop_loss=50300.0,
        take_profit=49550.0,
        strategy_name="VolatilityBreakout",
        strategy_version="v1",
        indicator_values={"rsi": 45, "atr": 200.0, "bb_bandwidth": 0.03},
        reasoning="Test SHORT signal",
    )


@pytest.fixture
def eth_signal_long():
    """A valid LONG Signal for ETH/USDT:USDT."""
    return Signal(
        timestamp=datetime.now(timezone.utc),
        symbol="ETH/USDT:USDT",
        side=TradeSide.LONG,
        entry_price=3000.0,
        stop_loss=2970.0,
        take_profit=3045.0,
        strategy_name="VolatilityBreakout",
        strategy_version="v1",
        reasoning="Test ETH LONG signal",
    )


@pytest.fixture
def sample_trade_open(btc_signal_long):
    """An OPEN Trade (no exit data)."""
    return Trade(
        trade_id="test_001",
        signal=btc_signal_long,
        position_size=0.5,
        status=TradeStatus.OPEN,
        entry_time=datetime.now(timezone.utc),
    )


@pytest.fixture
def sample_trade_closed_win(btc_signal_long):
    """A CLOSED winning Trade."""
    return Trade(
        trade_id="test_002",
        signal=btc_signal_long,
        position_size=0.5,
        status=TradeStatus.CLOSED,
        entry_time=datetime.now(timezone.utc) - timedelta(hours=1),
        exit_time=datetime.now(timezone.utc),
        exit_price=50450.0,
        realized_pnl=225.0,
        realized_pnl_pct=0.9,
    )


@pytest.fixture
def sample_trade_closed_loss(btc_signal_long):
    """A CLOSED losing Trade."""
    return Trade(
        trade_id="test_003",
        signal=btc_signal_long,
        position_size=0.5,
        status=TradeStatus.CLOSED,
        entry_time=datetime.now(timezone.utc) - timedelta(hours=1),
        exit_time=datetime.now(timezone.utc),
        exit_price=49700.0,
        realized_pnl=-150.0,
        realized_pnl_pct=-0.6,
    )


@pytest.fixture
def sample_position(btc_signal_long):
    """A Position from the LONG signal."""
    return Position(
        symbol="BTC/USDT:USDT",
        side=TradeSide.LONG,
        entry_price=50000.0,
        position_size=0.5,
        stop_loss=49700.0,
        take_profit=50450.0,
        entry_time=datetime.now(timezone.utc),
    )
