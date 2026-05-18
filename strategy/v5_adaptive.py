"""Strategy v5: Adaptive Trend Momentum

Key insight from v4 analysis:
- TP_MIN_PCT=6% floor completely dominated ATR-based TP calculation
  (6% = 27x ATR for BTC, 12x ATR for ETH, 19x ATR for SOL)
- Result: TP virtually never reachable within 60-bar force close
- All exits were either SL (2% floor) or force-close — kills profitability

v5 changes:
- No SL_MIN_PCT / TP_MIN_PCT floor — pure ATR-based values
- SL = 1.5x ATR (tight but respects market noise)
- TP = 3.0x ATR (reachable within 60 bars, 2:1 RR)
- RSI = 65/35 (more selective entries for higher WR)
- Same trend structure: EMA(100) slope + ADX ≥ 25 + 200 EMA filter
"""

from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

from core.models import Signal, TradeSide
from strategy.base import StrategyBase
from strategy.indicators import add_all_indicators, ema


PARAM_BOUNDS = {
    "trend_ema": (50, 200),
    "fast_ema": (5, 20),
    "slow_ema": (15, 50),
    "rsi_period": (10, 21),
    "rsi_entry": (50, 75),
    "atr_period": (10, 21),
    "atr_sl_mult": (0.8, 2.5),
    "atr_tp_mult": (1.5, 5.0),
    "volume_sma_period": (15, 30),
    "volume_mult": (0.8, 1.5),
    "slope_bars": (5, 20),
    "min_adx": (20, 35),
    "ema_slope_mult": (0, 10),
}


class TrendMomentumV5(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "trend_ema": 100,
            "fast_ema": 10,
            "slow_ema": 30,
            "rsi_period": 14,
            "rsi_entry": 65,
            "atr_period": 14,
            "atr_sl_mult": 1.5,
            "atr_tp_mult": 3.0,
            "volume_sma_period": 20,
            "volume_mult": 1.0,
            "slope_bars": 10,
            "min_adx": 25,
            "ema_slope_mult": 0.5,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "TrendMomentum"

    @property
    def version(self) -> str:
        return "v5"

    def required_lookback(self) -> int:
        return max(
            self._params["trend_ema"],
            self._params["slow_ema"],
            self._params["rsi_period"],
            self._params["atr_period"],
        ) + 10

    def describe(self) -> str:
        return (
            "Trend Momentum v5: EMA(100) slope + ADX(25) trend filter. "
            "EMA(10/30) cross + RSI(65/35) entry. "
            "SL=1.5x ATR, TP=3.0x ATR (pure ATR, no floor). "
            "Only trades aligned with 200 EMA direction."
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
        recent = series.iloc[-bars:].values
        if len(recent) < 2:
            return 0.0
        return float(np.polyfit(np.arange(len(recent)), recent, 1)[0])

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
            adx_period=14,
        )

        trend_col = f"ema_{p['trend_ema']}"
        if trend_col not in df.columns:
            df[trend_col] = ema(df["close"], p["trend_ema"])

        ema200_col = "ema_200"
        if ema200_col not in df.columns:
            df[ema200_col] = ema(df["close"], 200)

        required_cols = ["rsi", "atr", f"ema_{p['fast_ema']}", f"ema_{p['slow_ema']}",
                         trend_col, ema200_col, "volume_sma", "adx"]
        if any(col not in df.columns or pd.isna(df[col].iloc[-1]) for col in required_cols):
            return None

        current = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else current

        fast_col = f"ema_{p['fast_ema']}"
        slow_col = f"ema_{p['slow_ema']}"

        slope = self._ema_slope(df[trend_col], p["slope_bars"])
        trend_up = slope > p["ema_slope_mult"] * df["atr"].iloc[-1] * 0.001
        trend_down = slope < -p["ema_slope_mult"] * df["atr"].iloc[-1] * 0.001

        adx_val = float(current["adx"])
        if adx_val < p["min_adx"]:
            return None

        above_200ema = current["close"] > current[ema200_col]
        below_200ema = current["close"] < current[ema200_col]

        volume_ok = current["volume"] > current["volume_sma"] * p["volume_mult"]
        atr_val = current["atr"]
        if atr_val <= 0:
            return None

        fast_above = current[fast_col] > current[slow_col]
        prev_fast_above = prev[fast_col] > prev[slow_col]
        cross_up = not prev_fast_above and fast_above
        cross_down = prev_fast_above and not fast_above

        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar
        if current_bar == last_bar:
            return None

        # LONG: pure ATR-based SL/TP — no percentage floor
        if trend_up and cross_up and above_200ema and current["rsi"] > p["rsi_entry"] and volume_ok:
            entry = current["close"]
            sl = entry - p["atr_sl_mult"] * atr_val
            tp = entry + p["atr_tp_mult"] * atr_val

            return Signal(
                timestamp=datetime.now(timezone.utc),
                symbol=symbol,
                side=TradeSide.LONG,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp,
                strategy_name=self.name,
                strategy_version=self.version,
                indicator_values={"rsi": current["rsi"], "atr": atr_val, "adx": adx_val, "slope": slope},
                reasoning=f"v5 LONG: trend up (slope={slope:.2f}), EMA cross, ADX={adx_val:.1f}, RSI={current['rsi']:.1f}, above 200 EMA",
            )

        # SHORT
        if trend_down and cross_down and below_200ema and current["rsi"] < (100 - p["rsi_entry"]) and volume_ok:
            entry = current["close"]
            sl = entry + p["atr_sl_mult"] * atr_val
            tp = entry - p["atr_tp_mult"] * atr_val

            return Signal(
                timestamp=datetime.now(timezone.utc),
                symbol=symbol,
                side=TradeSide.SHORT,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp,
                strategy_name=self.name,
                strategy_version=self.version,
                indicator_values={"rsi": current["rsi"], "atr": atr_val, "adx": adx_val, "slope": slope},
                reasoning=f"v5 SHORT: trend down (slope={slope:.2f}), EMA cross, ADX={adx_val:.1f}, RSI={current['rsi']:.1f}, below 200 EMA",
            )

        return None
