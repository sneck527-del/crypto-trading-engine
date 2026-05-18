"""Technical indicators implemented with pure pandas/numpy.
No external TA library dependency — fully compatible with Python 3.14+."""

import numpy as np
import pandas as pd


def sma(series: pd.Series, length: int = 20) -> pd.Series:
    return series.rolling(window=length, min_periods=length).mean()


def ema(series: pd.Series, length: int = 20) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_gain = gain.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    result = 100 - (100 / (1 + rs))
    result[avg_loss == 0] = 100.0
    return result


def atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()


def bollinger_bands(close: pd.Series, length: int = 20, std: float = 2.0) -> pd.DataFrame:
    mid = sma(close, length)
    std_dev = close.rolling(window=length, min_periods=length).std()
    upper = mid + std_dev * std
    lower = mid - std_dev * std
    bandwidth = (upper - lower) / mid.replace(0, np.nan)
    return pd.DataFrame({"bb_upper": upper, "bb_mid": mid, "bb_lower": lower, "bb_bandwidth": bandwidth})


def keltner_channels(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 20, atr_mult: float = 1.5) -> pd.DataFrame:
    mid = ema(close, length)
    atr_val = atr(high, low, close, length)
    upper = mid + atr_mult * atr_val
    lower = mid - atr_mult * atr_val
    return pd.DataFrame({"keltner_upper": upper, "keltner_mid": mid, "keltner_lower": lower})


def add_bollinger_bands(df: pd.DataFrame, period: int = 20, std: float = 2.0) -> pd.DataFrame:
    result = bollinger_bands(df["close"], period, std)
    df["bb_upper"] = result["bb_upper"]
    df["bb_mid"] = result["bb_mid"]
    df["bb_lower"] = result["bb_lower"]
    df["bb_bandwidth"] = result["bb_bandwidth"]
    return df


def add_keltner_channels(df: pd.DataFrame, period: int = 20, atr_mult: float = 1.5) -> pd.DataFrame:
    result = keltner_channels(df["high"], df["low"], df["close"], period, atr_mult)
    df["keltner_upper"] = result["keltner_upper"]
    df["keltner_mid"] = result["keltner_mid"]
    df["keltner_lower"] = result["keltner_lower"]
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    df["rsi"] = rsi(df["close"], period)
    return df


def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    df["atr"] = atr(df["high"], df["low"], df["close"], period)
    return df


def add_ema(df: pd.DataFrame, fast: int = 12, slow: int = 26) -> pd.DataFrame:
    df[f"ema_{fast}"] = ema(df["close"], fast)
    df[f"ema_{slow}"] = ema(df["close"], slow)
    return df


def add_volume_sma(df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
    df["volume_sma"] = sma(df["volume"], period)
    return df


def add_adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    up = high.diff()
    down = -low.diff()
    plus_dm = ((up > down) & (up > 0)).astype(float) * up
    minus_dm = ((down > up) & (down > 0)).astype(float) * down
    plus_di = 100 * plus_dm.rolling(period).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.rolling(period).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["adx"] = dx.rolling(period).mean()
    return df


def add_all_indicators(
    df: pd.DataFrame,
    bb_period: int = 20,
    bb_std: float = 2.0,
    keltner_period: int = 20,
    keltner_atr_mult: float = 1.5,
    rsi_period: int = 14,
    atr_period: int = 14,
    ema_fast: int = 12,
    ema_slow: int = 26,
    volume_sma_period: int = 20,
    adx_period: int = 0,
) -> pd.DataFrame:
    # Skip if already computed (fast path for backtests that precompute once)
    if "bb_bandwidth" in df.columns:
        return df
    df = add_bollinger_bands(df, bb_period, bb_std)
    df = add_keltner_channels(df, keltner_period, keltner_atr_mult)
    df = add_rsi(df, rsi_period)
    df = add_atr(df, atr_period)
    df = add_ema(df, ema_fast, ema_slow)
    df = add_volume_sma(df, volume_sma_period)
    if adx_period > 0:
        df = add_adx(df, adx_period)
    return df
