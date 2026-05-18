"""Strategy v8: Multi-Timeframe Trend with Regime Adaptation

15m/30m trend-following with configurable modes per symbol.
Designed for smooth equity curve, compounding, and medium-high frequency.

Modes:
  trend_pullback (default) — EMA50 slope + ADX filter + pullback entry
    Works well on: BTC, SOL
  rsi_reversion — RSI(14) extremes + EMA100 trend filter
    Works well on: ETH

Core logic:
  Trend filter: EMA(50) slope on signal timeframe
  Pullback entry: price on correct side of EMA(20) with RSI confirmation
  Exit: ATR-based stop loss, no fixed TP (time-based exit via max bars)
  Regime filter: ADX ≥ 22 avoids chop

Defaults tuned for 15m timeframe, 0.5% risk per trade.
"""

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from core.models import Signal, TradeSide
from strategy.base import StrategyBase
from strategy.indicators import ema, rsi, atr, add_adx


PARAM_BOUNDS = {
    "mode": (0, 1),  # 0=trend_pullback, 1=rsi_reversion
    "trend_ema": (30, 100),
    "pullback_ema": (10, 40),
    "rsi_period": (7, 21),
    "rsi_lower": (20, 40),
    "rsi_upper": (60, 80),
    "adx_threshold": (15, 30),
    "sl_atr_mult": (1.0, 4.0),
    "max_bars": (24, 96),
}


class MTFTrendV8(StrategyBase):
    def __init__(self, **kwargs):
        self._params = {
            "mode": 0,  # 0=trend_pullback, 1=rsi_reversion
            "trend_ema": 50,
            "pullback_ema": 20,
            "rsi_period": 14,
            "rsi_lower": 40,
            "rsi_upper": 60,
            "adx_threshold": 22,
            "sl_atr_mult": 2.0,
            "max_bars": 48,
        }
        self._params.update(kwargs)
        self._last_bar: dict[str, int] = {}

    @property
    def name(self) -> str:
        return "MTFTrend"

    @property
    def version(self) -> str:
        return "v8"

    def required_lookback(self) -> int:
        p = self._params
        return max(p["trend_ema"], p["pullback_ema"], p["rsi_period"]) + 50

    def describe(self) -> str:
        mode = "Trend Pullback" if self._params["mode"] == 0 else "RSI Reversion"
        return (
            f"MTF Trend v8 ({mode}): "
            f"EMA{p['trend_ema']} trend + ADX filter. "
            f"Pullback entry EMA{p['pullback_ema']}. "
            f"SL={p['sl_atr_mult']}x ATR, no fixed TP. "
            f"Medium-frequency smooth compounding."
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

        # Bar tracking: one signal per bar
        last_bar = self._last_bar.get(symbol, 0)
        current_bar = len(df)
        self._last_bar[symbol] = current_bar
        if current_bar == last_bar:
            return None

        # Compute indicators
        trend_ema = ema(df["close"], p["trend_ema"])
        pullback_ema = ema(df["close"], p["pullback_ema"])
        rsi_vals = rsi(df["close"], p["rsi_period"])
        atr_vals = atr(df["high"], df["low"], df["close"], 14)

        # ADX
        df_adx = df.copy()
        add_adx(df_adx, 14)
        adx_vals = df_adx["adx"]

        # Check indicator validity
        for col in [trend_ema, pullback_ema, rsi_vals, atr_vals, adx_vals]:
            if col.iloc[-1] is None or pd.isna(col.iloc[-1]):
                return None

        current = df.iloc[-1]
        trend_val = float(trend_ema.iloc[-1])
        pullback_val = float(pullback_ema.iloc[-1])
        rsi_val = float(rsi_vals.iloc[-1])
        atr_val = float(atr_vals.iloc[-1])
        adx_val = float(adx_vals.iloc[-1])

        if atr_val <= 0:
            return None

        # Trend direction via EMA slope (5 bars)
        recent = trend_ema.iloc[-5:].values
        if len(recent) >= 2 and recent[0] != 0:
            import numpy as np
            slope = float(np.polyfit(np.arange(len(recent)), recent, 1)[0])
        else:
            slope = 0.0

        trend_up = slope > 0
        trend_down = slope < 0

        side: Optional[TradeSide] = None
        entry_price: Optional[float] = None
        sl: Optional[float] = None
        reasoning = ""
        ind_vals = {}

        if p["mode"] == 0:
            # --- Trend Pullback Mode ---
            if adx_val < p["adx_threshold"]:
                return None

            # Pullback: price was below/above EMA20 in recent bars
            lookback = 3
            pullback_occurred = False
            for i in range(1, lookback + 1):
                idx = -i - 1
                if len(df) > -idx and pd.notna(pullback_ema.iloc[idx]):
                    if df["low"].iloc[idx] < pullback_ema.iloc[idx]:
                        pullback_occurred = True
                        break
            pullback_up = False
            for i in range(1, lookback + 1):
                idx = -i - 1
                if len(df) > -idx and pd.notna(pullback_ema.iloc[idx]):
                    if df["high"].iloc[idx] > pullback_ema.iloc[idx]:
                        pullback_up = True
                        break

            if trend_up and adx_val >= p["adx_threshold"]:
                price_ok = current["close"] > trend_val
                above_ema20 = current["close"] > pullback_val
                rsi_ok = rsi_val < p["rsi_upper"]

                if price_ok and above_ema20 and rsi_ok and pullback_occurred:
                    sl = current["close"] - p["sl_atr_mult"] * atr_val
                    side = TradeSide.LONG
                    entry_price = current["close"]
                    reasoning = (
                        f"v8 LONG: trend up (slope={slope:.4f}), "
                        f"pullback recovered, ADX={adx_val:.1f}, RSI={rsi_val:.1f}"
                    )

            elif trend_down and adx_val >= p["adx_threshold"]:
                price_ok = current["close"] < trend_val
                below_ema20 = current["close"] < pullback_val
                rsi_ok = rsi_val > p["rsi_lower"]

                if price_ok and below_ema20 and rsi_ok and pullback_up:
                    sl = current["close"] + p["sl_atr_mult"] * atr_val
                    side = TradeSide.SHORT
                    entry_price = current["close"]
                    reasoning = (
                        f"v8 SHORT: trend down (slope={slope:.4f}), "
                        f"pullback failed, ADX={adx_val:.1f}, RSI={rsi_val:.1f}"
                    )

            ind_vals = {
                "adx": round(adx_val, 1),
                "rsi": round(rsi_val, 1),
                "atr": round(atr_val, 2),
                "trend_ema": round(trend_val, 2),
                "pullback_ema": round(pullback_val, 2),
            }

        else:
            # --- RSI Reversion Mode ---
            below_ema100 = current["close"] < trend_val
            above_ema100 = current["close"] > trend_val

            if rsi_val < p["rsi_lower"] and below_ema100:
                sl = current["close"] - p["sl_atr_mult"] * atr_val
                side = TradeSide.LONG
                entry_price = current["close"]
                reasoning = (
                    f"v8 LONG: RSI reversion ({rsi_val:.1f} < {p['rsi_lower']}), "
                    f"below EMA{p['trend_ema']}"
                )

            elif rsi_val > p["rsi_upper"] and above_ema100:
                sl = current["close"] + p["sl_atr_mult"] * atr_val
                side = TradeSide.SHORT
                entry_price = current["close"]
                reasoning = (
                    f"v8 SHORT: RSI reversion ({rsi_val:.1f} > {p['rsi_upper']}), "
                    f"above EMA{p['trend_ema']}"
                )

            ind_vals = {
                "rsi": round(rsi_val, 1),
                "atr": round(atr_val, 2),
                "adx": round(adx_val, 1),
                "trend_ema": round(trend_val, 2),
            }

        if side is None or entry_price is None or sl is None:
            return None

        tp = entry_price + 2 * (entry_price - sl) if side == TradeSide.LONG else entry_price - 2 * (sl - entry_price)

        # Round sl and tp to 2 decimal places
        sl_rounded = round(sl, 2)
        tp_rounded = round(tp, 2)

        return Signal(
            timestamp=datetime.now(timezone.utc),
            symbol=symbol,
            side=side,
            entry_price=entry_price,
            stop_loss=sl_rounded,
            take_profit=tp_rounded,
            strategy_name=self.name,
            strategy_version=self.version,
            indicator_values=ind_vals,
            reasoning=reasoning,
        )
