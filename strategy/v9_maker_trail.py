"""v9 Maker-Fee Trailing Stop — per-coin parameters (BTC/ETH/SOL)."""
from typing import Optional
import numpy as np
import pandas as pd

from strategy.base import StrategyBase
from strategy.indicators import ema, atr, sma
from core.models import Signal, TradeSide

# Per-coin configs from backtest optimization
COIN_CONFIGS = {
    "BTC/USDT:USDT": {
        "tf": "30min",
        "ema_p": 50,
        "sl_atr": 8.0,
        "risk_pct": 2.0,
        "trail_act": 2.0,
        "trail_dist": 0.3,
        "vol_mul": 0.1,  # Low threshold — forming candle has low volume
    },
    "ETH/USDT:USDT": {
        "tf": "30min",
        "ema_p": 60,
        "sl_atr": 3.0,
        "risk_pct": 0.5,
        "trail_act": 0.8,
        "trail_dist": 0.3,
        "vol_mul": 0.1,
    },
    "SOL/USDT:USDT": {
        "tf": "15min",
        "ema_p": 30,
        "sl_atr": 4.0,
        "risk_pct": 0.75,
        "trail_act": 0.8,
        "trail_dist": 0.2,
        "vol_mul": 0.01,  # Very low — forming candle has minimal volume
    },
}

DEFAULT_CFG = {"tf": "30min", "ema_p": 50, "sl_atr": 6.0, "risk_pct": 1.0,
               "trail_act": 1.0, "trail_dist": 0.3, "vol_mul": 0.1}

F_ENTRY = 0.0002
F_STOP = 0.0013
F_TP = 0.0002

PARAM_BOUNDS = {
    "ema_p": (10, 200),
    "sl_atr": (1.0, 15.0),
    "risk_pct": (0.1, 2.0),
    "trail_act": (0.3, 5.0),
    "trail_dist": (0.1, 2.0),
    "vol_mul": (0.3, 2.0),
}


class MakerTrailV9(StrategyBase):
    def __init__(self):
        self._params = dict(DEFAULT_CFG)

    @property
    def name(self) -> str:
        return "MakerTrailV9"

    @property
    def version(self) -> str:
        return "v9"

    def required_lookback(self) -> int:
        return 300

    def describe(self) -> str:
        return ("v9 Maker-Fee Trailing Stop: EMA trend + volume filter + ATR SL/TP. "
                "Per-coin params. BTC 30m/EMA50 SL8, ETH 30m/EMA60 SL3, SOL 15m/EMA30 SL4.")

    def get_params(self) -> dict:
        return dict(self._params)

    def set_params(self, params: dict) -> None:
        for k, v in params.items():
            if k in PARAM_BOUNDS:
                lo, hi = PARAM_BOUNDS[k]
                self._params[k] = max(lo, min(hi, v))

    @property
    def param_bounds(self) -> dict:
        return PARAM_BOUNDS

    def _load_cfg(self, symbol: str) -> dict:
        if symbol in COIN_CONFIGS:
            return dict(COIN_CONFIGS[symbol])
        return dict(DEFAULT_CFG)

    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        cfg = self._load_cfg(symbol)

        # Resample to strategy timeframe
        r = self._resample(df, cfg["tf"])
        if r is None or len(r) < cfg["ema_p"] + 20:
            return None

        h = r["high"].values; l = r["low"].values; c = r["close"].values
        v = r["volume"].values

        ema_v = ema(r["close"], cfg["ema_p"]).values
        atr_v = atr(r["high"], r["low"], r["close"], 14).values
        vol_sma = sma(r["volume"], 20).values

        i = len(c) - 1
        if i < max(cfg["ema_p"] + 5, 50):
            return None
        if np.isnan(ema_v[i]) or np.isnan(atr_v[i]) or atr_v[i] <= 0:
            return None
        if np.isnan(vol_sma[i]) or vol_sma[i] <= 0:
            return None

        # EMA slope
        slope = 0.0
        if i >= 5 and ema_v[i-4] != 0:
            slope = np.polyfit(np.arange(5), ema_v[i-4:i+1], 1)[0]

        # Entry logic (same as backtest)
        long_cond = c[i] > ema_v[i] and v[i] > vol_sma[i] * cfg["vol_mul"]
        short_cond = slope < 0 and c[i] < ema_v[i] and v[i] > vol_sma[i] * cfg["vol_mul"]

        if not long_cond and not short_cond:
            return None

        sl_atr = cfg["sl_atr"]
        f_entry = F_ENTRY

        if long_cond:
            side = TradeSide.LONG
            entry = c[i] * (1 + f_entry)
            sl = entry - sl_atr * atr_v[i]
            tp = entry + sl_atr * atr_v[i] * 3
        else:
            side = TradeSide.SHORT
            entry = c[i] * (1 - f_entry)
            sl = entry + sl_atr * atr_v[i]
            tp = entry - sl_atr * atr_v[i] * 3

        rd = abs(entry - sl)
        if rd <= 0:
            return None

        risk_amt = equity * (cfg["risk_pct"] / 100)
        pos_size = risk_amt / rd
        notional = pos_size * entry
        max_notional = equity * 20
        if notional <= 0 or notional >= max_notional:
            return None

        return Signal(
            timestamp=r.index[i],
            symbol=symbol,
            side=side,
            entry_price=round(entry, 2),
            stop_loss=round(sl, 2),
            take_profit=round(tp, 2),
            strategy_name=self.name,
            strategy_version=self.version,
            risk_pct=cfg["risk_pct"],
            trailing_activation_pct=cfg["trail_act"],
            trailing_distance_pct=cfg["trail_dist"],
        )

    @staticmethod
    def _resample(df: pd.DataFrame, tf: str) -> Optional[pd.DataFrame]:
        if df.empty:
            return None
        r = df.copy()
        if not isinstance(r.index, pd.DatetimeIndex):
            r["ts"] = pd.to_datetime(r["timestamp"], utc=True)
            r = r.set_index("ts")
        # Avoid re-resampling if already on target TF (approx)
        if tf == "15min":
            target_minutes = 15
        elif tf == "30min":
            target_minutes = 30
        else:
            target_minutes = 60
        # Check current resolution
        if len(r) >= 2:
            avg_span = (r.index[-1] - r.index[0]) / max(len(r) - 1, 1)
            current_minutes = avg_span.total_seconds() / 60
            if current_minutes >= target_minutes * 0.7:
                return r  # Already at or near target TF
        return r.resample(tf).agg({
            "open": "first", "high": "max", "low": "min",
            "close": "last", "volume": "sum"
        }).dropna()
