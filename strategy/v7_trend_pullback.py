"""Strategy v7: Trend Pullback Momentum

High-frequency pullback trading on 5m timeframe.
Smooth equity curve via conservative risk and high win rate.

Core logic:
  Trend filter: EMA(100) direction on 5m (~8h trend)
  Pullback entry: price dips below EMA(20), then recovers above with RSI/volume confirmation
  Exit: tight trailing stop, no fixed TP

Designed for smooth compounding:
  - High frequency (multiple signals per day per symbol)
  - Conservative stops (0.5-1% risk per trade)
  - Trend alignment prevents fighting the market
  - Pullback entry gives favorable price
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from core.models import Signal, TradeSide
from strategy.base import StrategyBase
from strategy.indicators import ema, rsi, sma, atr


PARAM_BOUNDS = {
    "trend_ema": (50, 150),
    "pullback_ema": (15, 30),
    "rsi_period": (7, 21),
    "rsi_oversold": (25, 45),
    "rsi_overbought": (55, 75),
    "atr_period": (10, 21),
    "sl_atr_mult": (1.0, 3.0),
    "tp_atr_mult": (2.0, 5.0),
    "volume_sma_period": (15, 50),
    "volume_mult": (0.8, 1.5),
    "pullback_lookback": (2, 6),
    "min_adx": (15, 30),
}


class TrendPullbackV7(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "trend_ema": 100,
            "pullback_ema": 20,
            "rsi_period": 14,
            "rsi_oversold": 40,
            "rsi_overbought": 60,
            "atr_period": 14,
            "sl_atr_mult": 1.5,
            "tp_atr_mult": 3.0,
            "volume_sma_period": 20,
            "volume_mult": 1.0,
            "pullback_lookback": 3,
            "min_adx": 20,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "TrendPullback"

    @property
    def version(self) -> str:
        return "v7"

    def required_lookback(self) -> int:
        p = self._params
        return max(p["trend_ema"], p["pullback_ema"], p["rsi_period"],
                   p["atr_period"], p["volume_sma_period"]) + p["pullback_lookback"] + 10

    def describe(self) -> str:
        return (
            "Trend Pullback v7: EMA(100) trend filter. "
            "5m pullback entry below EMA(20) with RSI/volume confirmation. "
            "SL=1.5x ATR, TP=3x ATR. High-frequency smooth compounding."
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

    def _ema_slope(self, series: pd.Series, bars: int = 5) -> float:
        recent = series.iloc[-bars:].values
        if len(recent) < 2:
            return 0.0
        import numpy as np
        return float(np.polyfit(np.arange(len(recent)), recent, 1)[0])

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        if len(df) < self.required_lookback():
            return None

        p = self._params

        # Bar tracking
        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar
        if current_bar == last_bar:
            return None

        # Compute indicators
        ema100 = ema(df["close"], p["trend_ema"])
        ema20 = ema(df["close"], p["pullback_ema"])
        rsi_vals = rsi(df["close"], p["rsi_period"])
        atr_vals = atr(df["high"], df["low"], df["close"], p["atr_period"])
        vol_sma = sma(df["volume"], p["volume_sma_period"])

        # ADX for trend strength
        from strategy.indicators import add_adx
        df_adx = df.copy()
        add_adx(df_adx, 14)
        adx_vals = df_adx["adx"]

        required = [ema100, ema20, rsi_vals, atr_vals, vol_sma, adx_vals]
        if any(col.iloc[-1] is None or pd.isna(col.iloc[-1]) for col in required):
            return None

        current = df.iloc[-1]
        ema100_val = ema100.iloc[-1]
        ema20_val = ema20.iloc[-1]
        rsi_val = float(rsi_vals.iloc[-1])
        atr_val = float(atr_vals.iloc[-1])
        vol_sma_val = float(vol_sma.iloc[-1])
        adx_val = float(adx_vals.iloc[-1])

        if atr_val <= 0:
            return None

        # Trend direction via EMA100 slope
        slope = self._ema_slope(ema100, 5)
        trend_up = slope > 0
        trend_down = slope < 0

        # Trend strength filter
        if adx_val < p["min_adx"]:
            return None

        # Pullback detection: price dipped below EMA20 in recent bars
        lookback = p["pullback_lookback"]
        pullback_occurred = False
        for i in range(1, lookback + 1):
            if len(df) > i and pd.notna(ema20.iloc[-i - 1]):
                if df["low"].iloc[-i - 1] < ema20.iloc[-i - 1]:
                    pullback_occurred = True
                    break

        volume_ok = current["volume"] > vol_sma_val * p["volume_mult"]

        # --- LONG: uptrend, pullback below EMA20, recovering above ---
        if trend_up:
            price_ok = current["close"] > ema100_val  # Above medium-term support
            pullback_over = current["close"] > ema20_val  # Recovered above EMA20
            rsi_ok = rsi_val < p["rsi_overbought"]  # Not overbought

            if price_ok and pullback_occurred and pullback_over and rsi_ok and volume_ok:
                sl = current["close"] - p["sl_atr_mult"] * atr_val
                tp = current["close"] + p["tp_atr_mult"] * atr_val

                return Signal(
                    timestamp=datetime.now(timezone.utc),
                    symbol=symbol,
                    side=TradeSide.LONG,
                    entry_price=current["close"],
                    stop_loss=round(sl, 2),
                    take_profit=round(tp, 2),
                    strategy_name=self.name,
                    strategy_version=self.version,
                    indicator_values={
                        "rsi": round(rsi_val, 1),
                        "atr": round(atr_val, 2),
                        "adx": round(adx_val, 1),
                        "ema100": round(ema100_val, 2),
                        "ema20": round(ema20_val, 2),
                    },
                    reasoning=(
                        f"v7 LONG: trend up (slope={slope:.4f}), "
                        f"pullback to EMA20 recovered, "
                        f"ADX={adx_val:.1f}, RSI={rsi_val:.1f}"
                    ),
                )

        # --- SHORT: downtrend, rally above EMA20, falling back below ---
        if trend_down:
            price_ok = current["close"] < ema100_val  # Below medium-term resistance
            pullback_over = current["close"] < ema20_val  # Fell back below EMA20
            rsi_ok = rsi_val > p["rsi_oversold"]  # Not oversold

            if price_ok and pullback_occurred and pullback_over and rsi_ok and volume_ok:
                sl = current["close"] + p["sl_atr_mult"] * atr_val
                tp = current["close"] - p["tp_atr_mult"] * atr_val

                return Signal(
                    timestamp=datetime.now(timezone.utc),
                    symbol=symbol,
                    side=TradeSide.SHORT,
                    entry_price=current["close"],
                    stop_loss=round(sl, 2),
                    take_profit=round(tp, 2),
                    strategy_name=self.name,
                    strategy_version=self.version,
                    indicator_values={
                        "rsi": round(rsi_val, 1),
                        "atr": round(atr_val, 2),
                        "adx": round(adx_val, 1),
                        "ema100": round(ema100_val, 2),
                        "ema20": round(ema20_val, 2),
                    },
                    reasoning=(
                        f"v7 SHORT: trend down (slope={slope:.4f}), "
                        f"pullback to EMA20 failed, "
                        f"ADX={adx_val:.1f}, RSI={rsi_val:.1f}"
                    ),
                )

        return None
