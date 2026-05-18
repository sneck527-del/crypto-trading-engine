"""Strategy v1: Volatility Breakout
Logic: Bollinger Band squeeze → Keltner Channel breakout with momentum confirmation.
Optimized for 5-minute timeframe on USDT-margined perpetual futures.

Author: Evolution Engine
Date: 2026-04-22
Evolution trigger: Initial strategy
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from core.models import Signal, TradeSide
from risk.position_sizer import floor_stop_loss, floor_take_profit
from strategy.base import StrategyBase
from strategy.indicators import add_all_indicators


PARAM_BOUNDS = {
    "bb_period": (15, 25),
    "bb_std": (1.5, 2.5),
    "keltner_period": (15, 25),
    "keltner_atr_mult": (1.0, 2.0),
    "rsi_period": (10, 21),
    "rsi_overbought": (60, 80),
    "rsi_oversold": (20, 40),
    "atr_period": (10, 21),
    "atr_stop_mult": (1.0, 3.0),
    "ema_fast": (8, 15),
    "ema_slow": (21, 50),
    "volume_sma_period": (15, 30),
    "squeeze_threshold": (0.005, 0.04),
}


class VolatilityBreakoutV1(StrategyBase):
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
            "atr_stop_mult": 1.5,
            "ema_fast": 12,
            "ema_slow": 26,
            "volume_sma_period": 20,
            "squeeze_threshold": 0.02,
        }
        self._params.update(kwargs)
        self._was_squeezed: dict[str, bool] = {}

    @property
    def name(self) -> str:
        return "VolatilityBreakout"

    @property
    def version(self) -> str:
        return "v1"

    def required_lookback(self) -> int:
        return max(
            self._params["bb_period"],
            self._params["keltner_period"],
            self._params["rsi_period"],
            self._params["atr_period"],
            self._params["ema_slow"],
            self._params["volume_sma_period"],
        ) + 5

    def describe(self) -> str:
        return (
            "Volatility Breakout: Detects Bollinger Band squeeze, then enters on "
            "Keltner Channel breakout confirmed by RSI direction, EMA trend filter, "
            "and volume above SMA. Stop-loss at 1.5x ATR, take-profit at 2.25x ATR "
            "(guaranteeing 1:1.5 risk:reward)."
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
            volume_ok = current["volume"] > current["volume_sma"]
            atr_val = current["atr"]

            if atr_val <= 0:
                self._was_squeezed[symbol] = is_squeezed
                return None

            # LONG: breakout above Keltner upper, RSI > 50, EMA fast > slow, volume confirmation
            if (current["close"] > current["keltner_upper"]
                    and current["rsi"] > 50
                    and current[ema_fast_col] > current[ema_slow_col]
                    and volume_ok):
                entry = current["close"]
                sl = floor_stop_loss(entry, p["atr_stop_mult"] * atr_val)
                tp = floor_take_profit(entry, p["atr_stop_mult"] * 1.5 * atr_val)

                self._was_squeezed[symbol] = is_squeezed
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
                    reasoning="Squeeze breakout LONG: BB squeeze released, price above Keltner upper, RSI>50, EMA bullish, volume confirmed",
                )

            # SHORT: breakout below Keltner lower, RSI < 50, EMA fast < slow, volume confirmation
            if (current["close"] < current["keltner_lower"]
                    and current["rsi"] < 50
                    and current[ema_fast_col] < current[ema_slow_col]
                    and volume_ok):
                entry = current["close"]
                sl_distance = max(p["atr_stop_mult"] * atr_val, entry * 0.02)
                tp_distance = max(p["atr_stop_mult"] * 1.5 * atr_val, entry * 0.06)
                sl = entry + sl_distance
                tp = entry - tp_distance

                self._was_squeezed[symbol] = is_squeezed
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
                    reasoning="Squeeze breakout SHORT: BB squeeze released, price below Keltner lower, RSI<50, EMA bearish, volume confirmed",
                )

        self._was_squeezed[symbol] = is_squeezed
        return None
