"""Composite strategy that delegates to per-symbol strategies.

Architecture:
- Default: TrendMomentumV4 (trend-following, SL=2% floor, TP=4% floor)
- ETH: MeanReversionV1 (BB+RSI mean reversion, tighter SL/TP)
- Easily extensible to add per-symbol strategy assignments
"""

from typing import Optional

import numpy as np
import pandas as pd

from core.models import Signal, TradeSide
from strategy.base import StrategyBase
from strategy.indicators import add_all_indicators, ema
from strategy.v4_optimized import TrendMomentumV4


class MeanReversionV1(StrategyBase):
    """Mean reversion on Bollinger Band extremes + RSI oversold/overbought.

    Enters counter-trend at BB extremes when RSI confirms exhaustion.
    Only trades when ADX < 22 (ranging — mean reversion works best).
    Tight SL/TP since the expected move is a snap-back to the mean.
    """

    def __init__(self, **kwargs):
        self._params = {
            "bb_period": 20,
            "bb_std": 2.0,
            "rsi_period": 14,
            "atr_period": 14,
            "rsi_oversold": 30,
            "rsi_overbought": 70,
            "max_adx": 22,
            "atr_sl_mult": 2.0,
            "atr_tp_mult": 2.0,
            "sl_min_pct": 1.5,
            "tp_min_pct": 2.5,
            "volume_mult": 0.8,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "MeanReversion"

    @property
    def version(self) -> str:
        return "mean-rev-v1"

    def required_lookback(self) -> int:
        return max(self._params["bb_period"], self._params["rsi_period"], self._params["atr_period"]) + 10

    def describe(self) -> str:
        return "Mean Reversion v1: BB extremes + RSI(30/70). ADX<22. Tight SL/TP."

    def get_params(self) -> dict:
        return dict(self._params)

    def set_params(self, params: dict) -> None:
        self._params.update(params)

    @property
    def param_bounds(self) -> dict:
        return {}

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        p = self._params
        if len(df) < self.required_lookback():
            return None

        # Ensure indicators exist
        df = add_all_indicators(df, bb_period=p["bb_period"], bb_std=p["bb_std"],
                                rsi_period=p["rsi_period"], atr_period=p["atr_period"],
                                volume_sma_period=20, adx_period=14)

        required_cols = ["rsi", "atr", "bb_lower", "bb_upper", "volume_sma", "adx"]
        if any(col not in df.columns or pd.isna(df[col].iloc[-1]) for col in required_cols):
            return None

        current = df.iloc[-1]
        atr_val = current["atr"]
        if atr_val <= 0:
            return None

        # Only trade in ranging markets — mean reversion works when ADX is low
        adx_val = float(current["adx"])
        if adx_val >= p["max_adx"]:
            return None

        volume_ok = current["volume"] > current["volume_sma"] * p["volume_mult"]

        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar
        if current_bar == last_bar:
            return None

        # LONG: RSI oversold + price near/at lower BB
        if current["rsi"] < p["rsi_oversold"] and current["close"] <= current["bb_lower"] * 1.005 and volume_ok:
            entry = current["close"]
            sl = entry - max(p["atr_sl_mult"] * atr_val, entry * (p["sl_min_pct"] / 100))
            tp = entry + max(p["atr_tp_mult"] * atr_val, entry * (p["tp_min_pct"] / 100))

            return Signal(
                timestamp=pd.Timestamp.now(),
                symbol=symbol, side=TradeSide.LONG,
                entry_price=entry, stop_loss=sl, take_profit=tp,
                strategy_name=self.name, strategy_version=self.version,
                indicator_values={"rsi": current["rsi"], "atr": atr_val, "adx": adx_val},
                reasoning=f"MeanRev LONG: RSI={current['rsi']:.0f} oversold, price at lower BB, ADX={adx_val:.0f}",
            )

        # SHORT: RSI overbought + price near/at upper BB
        if current["rsi"] > p["rsi_overbought"] and current["close"] >= current["bb_upper"] * 0.995 and volume_ok:
            entry = current["close"]
            sl = entry + max(p["atr_sl_mult"] * atr_val, entry * (p["sl_min_pct"] / 100))
            tp = entry - max(p["atr_tp_mult"] * atr_val, entry * (p["tp_min_pct"] / 100))

            return Signal(
                timestamp=pd.Timestamp.now(),
                symbol=symbol, side=TradeSide.SHORT,
                entry_price=entry, stop_loss=sl, take_profit=tp,
                strategy_name=self.name, strategy_version=self.version,
                indicator_values={"rsi": current["rsi"], "atr": atr_val, "adx": adx_val},
                reasoning=f"MeanRev SHORT: RSI={current['rsi']:.0f} overbought, price at upper BB, ADX={adx_val:.0f}",
            )

        return None


class CompositeStrategy(StrategyBase):
    """Delegates to per-symbol strategies.

    Default: TrendMomentumV4 (trend-following)
    ETH: MeanReversionV1 (mean reversion)
    """

    def __init__(self):
        self._trend = TrendMomentumV4()
        self._mean_rev = MeanReversionV1()
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "Composite"

    @property
    def version(self) -> str:
        return "v5"

    def required_lookback(self) -> int:
        return max(self._trend.required_lookback(), self._mean_rev.required_lookback())

    def describe(self) -> str:
        return "Composite: TrendMomentumV4 (BTC/SOL) + MeanReversionV1 (ETH)"

    def get_params(self) -> dict:
        return {"trend": self._trend.get_params(), "mean_rev": self._mean_rev.get_params()}

    def set_params(self, params: dict) -> None:
        if "trend" in params:
            self._trend.set_params(params["trend"])
        if "mean_rev" in params:
            self._mean_rev.set_params(params["mean_rev"])

    @property
    def param_bounds(self) -> dict:
        return {}

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        if "ETH" in symbol:
            return self._mean_rev.generate_signal(df, equity, symbol)
        return self._trend.generate_signal(df, equity, symbol)
