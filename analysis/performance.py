import numpy as np
import pandas as pd
from typing import Optional

from config.risk_constants import PER_TRADE_MAX_RISK_PCT, MIN_WINRATE_THRESHOLD, EVOLUTION_REVIEW_TRADE_COUNT
from core.models import Trade, TradeStatus, PerformanceMetrics


def compute_metrics(trades: list[Trade], equity: float, risk_free_rate: float = 0.04) -> PerformanceMetrics:
    closed = [t for t in trades if t.is_closed]
    if not closed:
        return PerformanceMetrics(
            total_trades=0, winning_trades=0, losing_trades=0,
            win_rate=0, avg_win=0, avg_loss=0, profit_factor=0,
            max_drawdown=0, max_drawdown_pct=0, sharpe_ratio=0,
            sortino_ratio=0, period_start=None, period_end=None,
        )

    wins = [t for t in closed if t.is_winner]
    losses = [t for t in closed if not t.is_winner]

    win_rate = len(wins) / len(closed) * 100
    avg_win = np.mean([t.realized_pnl_pct for t in wins]) if wins else 0.0
    avg_loss = abs(np.mean([t.realized_pnl_pct for t in losses])) if losses else 0.0

    gross_profit = sum(t.realized_pnl for t in wins) if wins else 0.0
    gross_loss = abs(sum(t.realized_pnl for t in losses)) if losses else 1e-10
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

    returns = [t.realized_pnl_pct / 100 for t in closed if t.realized_pnl_pct is not None]
    sharpe = 0.0
    sortino = 0.0
    if len(returns) > 1:
        mean_ret = np.mean(returns)
        std_ret = np.std(returns)
        if std_ret > 0:
            annualization = np.sqrt(252 * 288)  # 5m candles per year
            sharpe = (mean_ret - risk_free_rate / (252 * 288)) / std_ret * annualization
        downside = [r for r in returns if r < 0]
        downside_std = np.std(downside) if downside else 1e-10
        if downside_std > 0:
            sortino = (mean_ret - risk_free_rate / (252 * 288)) / downside_std * annualization

    equity_curve = _build_equity_curve(closed, equity)
    max_dd, max_dd_pct = _compute_max_drawdown(equity_curve)

    return PerformanceMetrics(
        total_trades=len(closed),
        winning_trades=len(wins),
        losing_trades=len(losses),
        win_rate=win_rate,
        avg_win=avg_win,
        avg_loss=avg_loss,
        profit_factor=profit_factor,
        max_drawdown=max_dd,
        max_drawdown_pct=max_dd_pct,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        period_start=closed[0].entry_time,
        period_end=closed[-1].exit_time,
        equity_curve=equity_curve,
    )


def should_trigger_evolution(trades: list[Trade]) -> bool:
    closed = [t for t in trades if t.is_closed]
    recent = closed[-EVOLUTION_REVIEW_TRADE_COUNT:]
    if len(recent) < EVOLUTION_REVIEW_TRADE_COUNT:
        return False

    wins = sum(1 for t in recent if t.is_winner)
    win_rate = wins / len(recent) * 100
    if win_rate < MIN_WINRATE_THRESHOLD:
        return True

    consecutive_sl = 0
    max_sl_amount = None
    for t in reversed(recent):
        if t.realized_pnl is not None and t.realized_pnl < 0:
            if max_sl_amount is None and t.signal is not None:
                max_sl_amount = abs(t.signal.entry_price - t.signal.stop_loss) * t.position_size
            if max_sl_amount and abs(t.realized_pnl) >= max_sl_amount * 0.95:
                consecutive_sl += 1
            else:
                break
        else:
            break

    from config.risk_constants import CONSECUTIVE_SL_TRIGGER
    return consecutive_sl >= CONSECUTIVE_SL_TRIGGER


def _build_equity_curve(trades: list[Trade], starting_equity: float) -> list[float]:
    equity = starting_equity
    curve = [equity]
    for t in trades:
        if t.realized_pnl is not None:
            equity += t.realized_pnl
            curve.append(equity)
    return curve


def _compute_max_drawdown(equity_curve: list[float]) -> tuple[float, float]:
    if not equity_curve:
        return 0.0, 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    max_dd_pct = 0.0
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        dd = peak - eq
        dd_pct = dd / peak * 100 if peak > 0 else 0
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
            max_dd = dd
    return max_dd, max_dd_pct
