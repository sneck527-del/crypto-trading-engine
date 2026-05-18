"""Strategy v2: Volatility Breakout (Optimized)

Changes from v1:
- SL widened to 2.0x ATR (was 1.5x) — reduces whipsaw
- TP widened to 5.0x ATR (was 2.25x) — RR improves from 1:1.5 to 1:2.5
  (breakeven win rate drops from 40% to 28.6%)
- 200 EMA soft filter: LONG preferred above, SHORT preferred below
  (not a hard gate — enters anyway if trend is neutral but conditions are strong)
- Volume threshold: 1.2x SMA (was 1.0x) — filters weak breakouts
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from core.models import Signal, TradeSide
from config.risk_constants import SL_MIN_PCT, TP_MIN_PCT
from risk.position_sizer import floor_stop_loss, floor_take_profit
from strategy.base import StrategyBase
from strategy.indicators import add_all_indicators, ema


PARAM_BOUNDS = {
    "bb_period": (15, 25),
    "bb_std": (1.5, 2.5),
    "keltner_period": (15, 25),
    "keltner_atr_mult": (1.0, 2.0),
    "rsi_period": (10, 21),
    "rsi_overbought": (60, 80),
    "rsi_oversold": (20, 40),
    "atr_period": (10, 21),
    "atr_stop_mult": (1.5, 3.0),
    "tp_atr_mult": (3.0, 6.0),
    "ema_fast": (8, 15),
    "ema_slow": (21, 50),
    "ema_trend": (150, 250),
    "volume_sma_period": (15, 30),
    "squeeze_threshold": (0.005, 0.04),
    "volume_mult": (0.8, 1.5),
}


class VolatilityBreakoutV2(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "bb_period": 20,
            "bb_std": 2.0,
            "keltner_period": 20,
            "keltner_atr_mult": 1.5,
            "rsi_period": 14,
            "rsi_overbought": 70,
            "rsi_oversold": 30,
            "atr_period": 14,
            "atr_stop_mult": 2.0,
            "tp_atr_mult": 5.0,
            "ema_fast": 12,
            "ema_slow": 26,
            "ema_trend": 200,
            "volume_sma_period": 20,
            "squeeze_threshold": 0.02,
            "volume_mult": 1.2,
        }
        self._params.update(kwargs)
        self._was_squeezed: dict[str, bool] = {}

    @property
    def name(self) -> str:
        return "VolatilityBreakout"

    @property
    def version(self) -> str:
        return "v2"

    def required_lookback(self) -> int:
        return max(
            self._params["bb_period"],
            self._params["keltner_period"],
            self._params["rsi_period"],
            self._params["atr_period"],
            self._params["ema_slow"],
            self._params["ema_trend"],
            self._params["volume_sma_period"],
        ) + 5

    def describe(self) -> str:
        return (
            "Volatility Breakout v2: BB squeeze → Keltner breakout. "
            "SL=2.0x ATR, TP=5.0x ATR (1:2.5 risk:reward). "
            "Soft 200 EMA trend filter, volume 1.2x SMA confirmation."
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

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        if len(df) < self.required_lookback():
            return None

        p = self._params
        df = add_all_indicators(
            df,
            bb_period=p["bb_period"],
            bb_std=p["bb_std"],
            keltner_period=p["keltner_period"],
            keltner_atr_mult=p["keltner_atr_mult"],
            rsi_period=p["rsi_period"],
            atr_period=p["atr_period"],
            ema_fast=p["ema_fast"],
            ema_slow=p["ema_slow"],
            volume_sma_period=p["volume_sma_period"],
        )

        # 200 EMA trend
        trend_col = f"ema_{p['ema_trend']}"
        if trend_col not in df.columns:
            df[trend_col] = ema(df["close"], p["ema_trend"])

        required_cols = ["bb_bandwidth", "keltner_upper", "keltner_lower",
                         "rsi", "atr", f"ema_{p['ema_fast']}", f"ema_{p['ema_slow']}",
                         "volume_sma"]
        if any(col not in df.columns or df[col].iloc[-1] != df[col].iloc[-1] for col in required_cols):
            return None

        current = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else current

        is_squeezed = current["bb_bandwidth"] < p["squeeze_threshold"]
        was_squeezed = self._was_squeezed.get(symbol, False)

        if was_squeezed and not is_squeezed:
            ema_fast_col = f"ema_{p['ema_fast']}"
            ema_slow_col = f"ema_{p['ema_slow']}"
            volume_ok = current["volume"] > current["volume_sma"] * p["volume_mult"]
            atr_val = current["atr"]

            if atr_val <= 0:
                self._was_squeezed[symbol] = is_squeezed
                return None

            # Trend context (used in reasoning, not a hard gate)
            trend_col_val = current.get(trend_col, 0) if trend_col in current.index else 0
            above_trend = current["close"] > trend_col_val
            below_trend = current["close"] < trend_col_val

            # LONG: breakout up, RSI > 50, EMA bullish, volume OK
            if (current["close"] > current["keltner_upper"]
                    and current["rsi"] > 50
                    and current[ema_fast_col] > current[ema_slow_col]
                    and volume_ok):
                # Prefer LONG above 200 EMA, but still take counter-trend breakouts
                if above_trend or True:  # 200 EMA is informational, not a gate
                    entry = current["close"]
                    sl = floor_stop_loss(entry, p["atr_stop_mult"] * atr_val)
                    tp = floor_take_profit(entry, p["tp_atr_mult"] * atr_val)

                    self._was_squeezed[symbol] = is_squeezed
                    dir_tag = "trend-LONG" if above_trend else "counter-trend LONG"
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
                            "bb_bandwidth": current["bb_bandwidth"],
                            "ema_fast": current[ema_fast_col],
                            "ema_slow": current[ema_slow_col],
                        },
                        reasoning=f"v2 {dir_tag}: squeeze release, RSI>50, volume. RR 1:{((tp-entry)/(entry-sl)):.1f}",
                    )

            # SHORT: breakdown, RSI < 50, EMA bearish, volume OK
            if (current["close"] < current["keltner_lower"]
                    and current["rsi"] < 50
                    and current[ema_fast_col] < current[ema_slow_col]
                    and volume_ok):
                if below_trend or True:
                    entry = current["close"]
                    sl_distance = max(p["atr_stop_mult"] * atr_val, entry * (SL_MIN_PCT / 100))
                    tp_distance = max(p["tp_atr_mult"] * atr_val, entry * (TP_MIN_PCT / 100))
                    sl = entry + sl_distance
                    tp = entry - tp_distance

                    self._was_squeezed[symbol] = is_squeezed
                    dir_tag = "trend-SHORT" if below_trend else "counter-trend SHORT"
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
                            "bb_bandwidth": current["bb_bandwidth"],
                            "ema_fast": current[ema_fast_col],
                            "ema_slow": current[ema_slow_col],
                        },
                        reasoning=f"v2 {dir_tag}: squeeze release, RSI<50, volume. RR 1:{(sl-entry)/(entry-tp):.1f}",
                    )

        self._was_squeezed[symbol] = is_squeezed
        return None
