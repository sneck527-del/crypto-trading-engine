"""Strategy v6: Delphi II Aggressive

Multi-timeframe trend-following system adapted from the classic Delphi II Aggressive
design. Uses daily bars for trend filter and the engine's configured timeframe (1h
recommended) for entry signals.

Trend Filter (daily):
  Long:  Close > EMA(50) AND EMA(20) > EMA(50)
  Short: Close < EMA(50) AND EMA(20) < EMA(50)

Entry (intraday):
  Range      = ATR(20) x K  (K = aggressive coefficient)
  Upper Band = Highest(High, 10) + Range
  Lower Band = Lowest(Low, 10) - Range
  Long       = daily trend LONG AND price breaks above Upper Band
  Short      = daily trend SHORT AND price breaks below Lower Band

Exit:
  Initial SL  = Entry +/- 2 x ATR(20)
  Trailing    = activates after ~4 x ATR profit, trails at 1.5 x ATR
                (engine-level trailing stop handles this at runtime)
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from core.models import Signal, TradeSide
from strategy.base import StrategyBase
from strategy.indicators import ema, atr


PARAM_BOUNDS = {
    "trend_ema_fast": (10, 30),
    "trend_ema_slow": (40, 60),
    "aggressive_k": (0.5, 4.0),
    "lookback_high": (5, 20),
    "lookback_low": (5, 20),
    "atr_period": (14, 26),
    "sl_atr_mult": (1.0, 3.5),
    "trail_activate_atr": (2.0, 6.0),
}


class DelphiAggressiveV6(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "trend_ema_fast": 20,
            "trend_ema_slow": 50,
            "aggressive_k": 1.25,
            "lookback_high": 10,
            "lookback_low": 10,
            "atr_period": 20,
            "sl_atr_mult": 2.0,
            "trail_activate_atr": 4.0,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "DelphiAggressive"

    @property
    def version(self) -> str:
        return "v6"

    def required_lookback(self) -> int:
        p = self._params
        return max(p["atr_period"], p["lookback_high"], p["lookback_low"]) + p["trend_ema_slow"] + 10

    def describe(self) -> str:
        return (
            "Delphi II Aggressive v6: Multi-timeframe trend-following. "
            "Daily EMA(20/50) direction filter. "
            "Hourly volatility channel entry: Highest(10)/Lowest(10) +/- ATR(20)*K. "
            "SL=2x ATR, trailing activates at 4x ATR profit."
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

    def _resample_daily(self, df: pd.DataFrame) -> Optional[pd.DataFrame]:
        """Resample intraday data to daily bars for trend filter."""
        if not isinstance(df.index, pd.DatetimeIndex):
            return None
        daily = df.resample("D").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        })
        daily.dropna(inplace=True)
        return daily

    def _daily_trend(self, df: pd.DataFrame) -> tuple[str, float, float]:
        """
        Determine daily trend direction.
        Returns: ("long"|"short"|"neutral", ema_fast_val, ema_slow_val)
        """
        p = self._params
        daily = self._resample_daily(df)
        if daily is None or len(daily) < p["trend_ema_slow"] + 1:
            return "neutral", 0.0, 0.0

        ema_fast = ema(daily["close"], p["trend_ema_fast"])
        ema_slow = ema(daily["close"], p["trend_ema_slow"])

        close = daily["close"].iloc[-1]
        ema_fast_val = ema_fast.iloc[-1]
        ema_slow_val = ema_slow.iloc[-1]

        if pd.isna(ema_fast_val) or pd.isna(ema_slow_val):
            return "neutral", 0.0, 0.0

        if close > ema_slow_val and ema_fast_val > ema_slow_val:
            return "long", ema_fast_val, ema_slow_val
        elif close < ema_slow_val and ema_fast_val < ema_slow_val:
            return "short", ema_fast_val, ema_slow_val
        else:
            return "neutral", ema_fast_val, ema_slow_val

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        if len(df) < self.required_lookback():
            return None

        p = self._params

        # Bar tracking: one signal per bar
        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar
        if current_bar == last_bar:
            return None

        # --- Daily trend filter ---
        trend, ema_fast_val, ema_slow_val = self._daily_trend(df)
        if trend == "neutral":
            return None

        # --- Intraday indicators ---
        atr_series = atr(df["high"], df["low"], df["close"], p["atr_period"])
        if pd.isna(atr_series.iloc[-1]):
            return None

        current_atr = atr_series.iloc[-1]
        range_val = current_atr * p["aggressive_k"]

        # Volatility channel (shift(1) to exclude current bar — lookback is prior bars only)
        highest_high = df["high"].rolling(window=p["lookback_high"]).max().shift(1)
        lowest_low = df["low"].rolling(window=p["lookback_low"]).min().shift(1)
        upper_band = highest_high + range_val
        lower_band = lowest_low - range_val

        current = df.iloc[-1]
        entry_price: Optional[float] = None
        side: Optional[TradeSide] = None

        if trend == "long" and current["high"] > upper_band.iloc[-1]:
            entry_price = current["close"]
            side = TradeSide.LONG

        elif trend == "short" and current["low"] < lower_band.iloc[-1]:
            entry_price = current["close"]
            side = TradeSide.SHORT

        if side is None or entry_price is None:
            return None

        # SL/TP: initial stop at 2x ATR, TP set to trailing activation point
        sl_distance = p["sl_atr_mult"] * current_atr
        if side == TradeSide.LONG:
            sl = entry_price - sl_distance
            tp = entry_price + (p["trail_activate_atr"] * current_atr)
        else:
            sl = entry_price + sl_distance
            tp = entry_price - (p["trail_activate_atr"] * current_atr)

        reasoning = (
            f"v6 {side.value.upper()}: daily trend {trend} "
            f"(EMA{p['trend_ema_fast']}={ema_fast_val:.2f}, EMA{p['trend_ema_slow']}={ema_slow_val:.2f}), "
            f"channel breakout, ATR(20)={current_atr:.2f}, K={p['aggressive_k']}"
        )

        return Signal(
            timestamp=datetime.now(timezone.utc),
            symbol=symbol,
            side=side,
            entry_price=entry_price,
            stop_loss=round(sl, 2),
            take_profit=round(tp, 2),
            strategy_name=self.name,
            strategy_version=self.version,
            indicator_values={
                "atr": round(current_atr, 2),
                "trend_ema_fast": round(ema_fast_val, 2),
                "trend_ema_slow": round(ema_slow_val, 2),
                "aggressive_k": p["aggressive_k"],
            },
            reasoning=reasoning,
        )
