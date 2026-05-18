"""Strategy v3: Trend Momentum

Pure trend-following approach — no squeeze detection.
Logic:
- 1. Check EMA slope: only trade when EMA(50) is rising (long) or falling (short)
- 2. Entry on fast EMA cross (+ RSI confirmation)
- 3. SL = 1.5x ATR, TP = 4.5x ATR (1:3 risk:reward)
- 4. Only take trades aligned with the trend direction
"""

from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

from core.models import Signal, TradeSide
from config.risk_constants import SL_MIN_PCT, TP_MIN_PCT
from risk.position_sizer import floor_stop_loss, floor_take_profit
from strategy.base import StrategyBase
from strategy.indicators import add_all_indicators, ema, sma


PARAM_BOUNDS = {
    "trend_ema": (30, 100),
    "fast_ema": (5, 15),
    "slow_ema": (15, 40),
    "rsi_period": (10, 21),
    "rsi_threshold": (50, 65),
    "atr_period": (10, 21),
    "atr_stop_mult": (1.0, 2.5),
    "tp_atr_mult": (1.5, 6.0),
    "volume_sma_period": (15, 30),
    "volume_mult": (0.8, 1.5),
    "slope_bars": (3, 20),
    "min_adx": (15, 35),
}


class TrendMomentumV3(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "trend_ema": 50,
            "fast_ema": 9,
            "slow_ema": 21,
            "rsi_period": 14,
            "rsi_threshold": 55,
            "atr_period": 14,
            "atr_stop_mult": 1.5,
            "tp_atr_mult": 2.25,
            "volume_sma_period": 20,
            "volume_mult": 1.0,
            "slope_bars": 10,
            "min_adx": 22,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "TrendMomentum"

    @property
    def version(self) -> str:
        return "v3"

    def required_lookback(self) -> int:
        return max(
            self._params["trend_ema"],
            self._params["slow_ema"],
            self._params["rsi_period"],
            self._params["atr_period"],
            self._params["volume_sma_period"],
        ) + 10

    def describe(self) -> str:
        return (
            "Trend Momentum v3: EMA(50) slope trend filter, "
            "EMA(9/21) cross entry with RSI confirmation. "
            "SL=1.5x ATR, TP=2.25x ATR (1:1.5 risk:reward). "
            "Only trades aligned with trend direction."
        )

    def get_params(self) -> dict:
        return dict(self._params)

    def set_params(self, params: dict) -> None:
        for key, value in params.items():
            if key in PARAM_BOUNDS:
                lo, hi = PARAM_BOUNDS[key]
                self._params[key] = max(lo, min(hi, value))

    @property
    def param_bounds(self) -> dict:
        return PARAM_BOUNDS

    def _ema_slope(self, series: pd.Series, bars: int = 10) -> float:
        """Linear regression slope of EMA over last N bars."""
        recent = series.iloc[-bars:].values
        if len(recent) < 2:
            return 0.0
        x = np.arange(len(recent))
        slope = np.polyfit(x, recent, 1)[0]
        return slope

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        if len(df) < self.required_lookback():
            return None

        p = self._params
        df = add_all_indicators(
            df,
            rsi_period=p["rsi_period"],
            atr_period=p["atr_period"],
            ema_fast=p["fast_ema"],
            ema_slow=p["slow_ema"],
            volume_sma_period=p["volume_sma_period"],
        )

        # Add trend EMA
        trend_col = f"ema_{p['trend_ema']}"
        if trend_col not in df.columns:
            df[trend_col] = ema(df["close"], p["trend_ema"])

        required_cols = ["rsi", "atr", f"ema_{p['fast_ema']}", f"ema_{p['slow_ema']}",
                         trend_col, "volume_sma", "adx"]
        if any(col not in df.columns or df[col].iloc[-1] != df[col].iloc[-1] for col in required_cols):
            return None

        current = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else current

        fast_col = f"ema_{p['fast_ema']}"
        slow_col = f"ema_{p['slow_ema']}"

        # Trend direction: slope of trend_ema
        slope = self._ema_slope(df[trend_col], p["slope_bars"])
        trend_up = slope > 0
        trend_down = slope < 0

        # Trend strength (ADX)
        adx_val = float(current["adx"]) if "adx" in current.index else 0.0
        trend_strong = adx_val >= p["min_adx"]

        # Skip if trend is too weak
        if not trend_strong:
            return None

        volume_ok = current["volume"] > current["volume_sma"] * p["volume_mult"]
        atr_val = current["atr"]

        if atr_val <= 0:
            return None

        # EMA cross detection
        fast_above = current[fast_col] > current[slow_col]
        prev_fast_above = prev[fast_col] > prev[slow_col]
        cross_up = not prev_fast_above and fast_above
        cross_down = prev_fast_above and not fast_above

        # Prevent duplicate signals on same bar
        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar

        if current_bar == last_bar:
            return None

        # LONG: trend up + EMA cross up + RSI above threshold + volume
        if trend_up and cross_up and current["rsi"] > p["rsi_threshold"] and volume_ok:
            entry = current["close"]
            sl = floor_stop_loss(entry, p["atr_stop_mult"] * atr_val)
            tp = floor_take_profit(entry, p["tp_atr_mult"] * atr_val)

            return Signal(
                timestamp=datetime.now(timezone.utc),
                symbol=symbol,
                side=TradeSide.LONG,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp,
                strategy_name=self.name,
                strategy_version=self.version,
                indicator_values={
                    "rsi": current["rsi"],
                    "atr": atr_val,
                    "adx": adx_val,
                    "trend_slope": slope,
                },
                reasoning=f"v3 LONG: trend up (slope={slope:.4f}), EMA cross, ADX={adx_val:.1f}, RSI={current['rsi']:.1f}. RR 1:{((tp-entry)/(entry-sl)):.1f}",
            )

        # SHORT: trend down + EMA cross down + RSI below (100-threshold) + volume
        if trend_down and cross_down and current["rsi"] < (100 - p["rsi_threshold"]) and volume_ok:
            entry = current["close"]
            sl_distance = max(p["atr_stop_mult"] * atr_val, entry * (SL_MIN_PCT / 100))
            tp_distance = max(p["tp_atr_mult"] * atr_val, entry * (TP_MIN_PCT / 100))
            sl = entry + sl_distance
            tp = entry - tp_distance

            return Signal(
                timestamp=datetime.now(timezone.utc),
                symbol=symbol,
                side=TradeSide.SHORT,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp,
                strategy_name=self.name,
                strategy_version=self.version,
                indicator_values={
                    "rsi": current["rsi"],
                    "atr": atr_val,
                    "adx": adx_val,
                    "trend_slope": slope,
                },
                reasoning=f"v3 SHORT: trend down (slope={slope:.4f}), EMA cross, ADX={adx_val:.1f}, RSI={current['rsi']:.1f}. RR 1:{(sl-entry)/(entry-tp):.1f}",
            )

        return None
