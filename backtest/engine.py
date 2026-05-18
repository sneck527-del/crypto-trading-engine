import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from config.risk_constants import MIN_RISK_REWARD_RATIO, PER_TRADE_MAX_RISK_PCT
from core.models import Signal, TradeSide, PerformanceMetrics
from strategy.base import StrategyBase

logger = logging.getLogger(__name__)


@dataclass
class BacktestResult:
    strategy_name: str
    strategy_version: str
    symbol: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win_pct: float
    avg_loss_pct: float
    profit_factor: float
    max_drawdown_pct: float
    sharpe_ratio: float
    total_return_pct: float
    initial_equity: float
    final_equity: float
    equity_curve: list[float] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)


class BacktestEngine:
    def __init__(self, commission: float = 0.0006, initial_equity: float = 10000.0, max_bars: int = 60,
                 enable_trailing: bool = False, trail_activation_pct: float = 2.0, trail_distance_pct: float = 1.5):
        self._commission = commission
        self._initial_equity = initial_equity
        self._max_bars = max_bars
        self._enable_trailing = enable_trailing
        self._trail_activation_pct = trail_activation_pct
        self._trail_distance_pct = trail_distance_pct

    def run(self, strategy: StrategyBase, df: pd.DataFrame, symbol: str) -> BacktestResult:
        equity = self._initial_equity
        peak_equity = equity
        max_drawdown = 0.0
        equity_curve = [equity]
        trades = []
        position: Optional[dict] = None

        lookback = strategy.required_lookback()

        for i in range(lookback, len(df)):
            window = df.iloc[:i + 1]

            if position is not None:
                candle = df.iloc[i]
                pos = position

                # Trailing stop: track peak and adjust SL after activation threshold
                if self._enable_trailing:
                    if pos["side"] == TradeSide.LONG:
                        peak = max(pos.get("peak", pos["entry"]), candle["high"])
                        pos["peak"] = peak
                        pnl_pct = (peak - pos["entry"]) / pos["entry"] * 100
                        if pnl_pct >= self._trail_activation_pct:
                            new_sl = peak * (1 - self._trail_distance_pct / 100)
                            if new_sl > pos["stop_loss"]:
                                pos["stop_loss"] = new_sl
                    else:
                        valley = min(pos.get("valley", pos["entry"]), candle["low"])
                        pos["valley"] = valley
                        pnl_pct = (pos["entry"] - valley) / pos["entry"] * 100
                        if pnl_pct >= self._trail_activation_pct:
                            new_sl = valley * (1 + self._trail_distance_pct / 100)
                            if new_sl < pos["stop_loss"]:
                                pos["stop_loss"] = new_sl

                if pos["side"] == TradeSide.LONG:
                    if candle["low"] <= pos["stop_loss"]:
                        exit_price = pos["stop_loss"]
                        pnl_dollars = (exit_price - pos["entry"]) * pos["pos_size"]
                        equity += pnl_dollars
                        pnl_pct = pnl_dollars / (equity - pnl_dollars) * 100 if (equity - pnl_dollars) > 0 else 0.0
                        trades.append(self._close_trade(pos, exit_price, pnl_pct, i))
                        position = None
                    elif candle["high"] >= pos["take_profit"]:
                        exit_price = pos["take_profit"]
                        pnl_dollars = (exit_price - pos["entry"]) * pos["pos_size"]
                        equity += pnl_dollars
                        pnl_pct = pnl_dollars / (equity - pnl_dollars) * 100 if (equity - pnl_dollars) > 0 else 0.0
                        trades.append(self._close_trade(pos, exit_price, pnl_pct, i))
                        position = None
                else:
                    if candle["high"] >= pos["stop_loss"]:
                        exit_price = pos["stop_loss"]
                        pnl_dollars = (pos["entry"] - exit_price) * pos["pos_size"]
                        equity += pnl_dollars
                        pnl_pct = pnl_dollars / (equity - pnl_dollars) * 100 if (equity - pnl_dollars) > 0 else 0.0
                        trades.append(self._close_trade(pos, exit_price, pnl_pct, i))
                        position = None
                    elif candle["low"] <= pos["take_profit"]:
                        exit_price = pos["take_profit"]
                        pnl_dollars = (pos["entry"] - exit_price) * pos["pos_size"]
                        equity += pnl_dollars
                        pnl_pct = pnl_dollars / (equity - pnl_dollars) * 100 if (equity - pnl_dollars) > 0 else 0.0
                        trades.append(self._close_trade(pos, exit_price, pnl_pct, i))
                        position = None

                if position is not None and i - pos["entry_bar"] >= self._max_bars:
                    exit_price = candle["close"]
                    if pos["side"] == TradeSide.LONG:
                        pnl_dollars = (exit_price - pos["entry"]) * pos["pos_size"]
                    else:
                        pnl_dollars = (pos["entry"] - exit_price) * pos["pos_size"]
                    equity += pnl_dollars
                    pnl_pct = pnl_dollars / (equity - pnl_dollars) * 100 if (equity - pnl_dollars) > 0 else 0.0
                    trades.append(self._close_trade(pos, exit_price, pnl_pct, i))
                    position = None

            if position is None and equity > 0:
                signal = strategy.generate_signal(window, equity, symbol)
                if signal and signal.risk_reward_ratio >= MIN_RISK_REWARD_RATIO:
                    risk_distance = abs(signal.entry_price - signal.stop_loss)
                    if risk_distance > 0:
                        risk_amount = equity * (PER_TRADE_MAX_RISK_PCT / 100)
                        pos_size = risk_amount / risk_distance
                        notional = pos_size * signal.entry_price
                        if notional > 0 and notional <= equity * 10:
                            commission_cost = notional * self._commission
                            position = {
                                "entry": signal.entry_price,
                                "stop_loss": signal.stop_loss,
                                "take_profit": signal.take_profit,
                                "side": signal.side,
                                "pos_size": pos_size,
                                "entry_bar": i,
                                "commission": commission_cost,
                            }
                            equity -= commission_cost

            if equity > peak_equity:
                peak_equity = equity
            dd = (peak_equity - equity) / peak_equity * 100
            if dd > max_drawdown:
                max_drawdown = dd

            equity_curve.append(equity)

        return self._compute_results(strategy, symbol, trades, equity_curve)

    def _close_trade(self, pos: dict, exit_price: float, pnl_pct: float, bar_index: int) -> dict:
        return {
            "entry_price": pos["entry"],
            "exit_price": exit_price,
            "side": pos["side"].value,
            "pnl_pct": pnl_pct,
            "bar_held": bar_index - pos["entry_bar"],
        }

    def _compute_results(self, strategy: StrategyBase, symbol: str, trades: list[dict], equity_curve: list[float]) -> BacktestResult:
        if not trades:
            return BacktestResult(
                strategy_name=strategy.name,
                strategy_version=strategy.version,
                symbol=symbol,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                win_rate=0.0,
                avg_win_pct=0.0,
                avg_loss_pct=0.0,
                profit_factor=0.0,
                max_drawdown_pct=0.0,
                sharpe_ratio=0.0,
                total_return_pct=0.0,
                initial_equity=self._initial_equity,
                final_equity=equity_curve[-1] if equity_curve else self._initial_equity,
                equity_curve=equity_curve,
                trades=trades,
            )

        wins = [t for t in trades if t["pnl_pct"] > 0]
        losses = [t for t in trades if t["pnl_pct"] <= 0]
        win_rate = len(wins) / len(trades) * 100

        avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0.0
        avg_loss = abs(np.mean([t["pnl_pct"] for t in losses])) if losses else 0.0

        gross_profit = sum(t["pnl_pct"] for t in wins) if wins else 0.0
        gross_loss = abs(sum(t["pnl_pct"] for t in losses)) if losses else 1e-10
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

        peak = self._initial_equity
        max_dd = 0.0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak * 100
            if dd > max_dd:
                max_dd = dd

        returns = np.diff(equity_curve) / equity_curve[:-1] if len(equity_curve) > 1 else [0]
        sharpe = 0.0
        if len(returns) > 1 and np.std(returns) > 0:
            sharpe = float(np.mean(returns) / np.std(returns) * np.sqrt(252 * 288))

        final_equity = equity_curve[-1] if equity_curve else self._initial_equity
        total_return = (final_equity - self._initial_equity) / self._initial_equity * 100

        return BacktestResult(
            strategy_name=strategy.name,
            strategy_version=strategy.version,
            symbol=symbol,
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            win_rate=win_rate,
            avg_win_pct=avg_win,
            avg_loss_pct=avg_loss,
            profit_factor=profit_factor,
            max_drawdown_pct=max_dd,
            sharpe_ratio=sharpe,
            total_return_pct=total_return,
            initial_equity=self._initial_equity,
            final_equity=final_equity,
            equity_curve=equity_curve,
            trades=trades,
        )
