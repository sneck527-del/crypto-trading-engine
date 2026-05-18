from dataclasses import dataclass
from enum import Enum
from typing import Optional

from evolution.observer import ObservationData
from config.risk_constants import MIN_WINRATE_THRESHOLD, CONSECUTIVE_SL_TRIGGER


class ReviewAction(Enum):
    NO_CHANGE = "no_change"
    PARAM_TUNE = "param_tune"
    LOGIC_RECONSTRUCT = "logic_reconstruct"


@dataclass
class ReviewResult:
    action: ReviewAction
    diagnosis: str
    win_rate: float
    consecutive_sl: int
    failing_params: list[str] = None

    def __post_init__(self):
        if self.failing_params is None:
            self.failing_params = []


class Reviewer:
    def review(self, observation: ObservationData) -> ReviewResult:
        trades = observation.recent_trades
        if trades.empty:
            return ReviewResult(
                action=ReviewAction.NO_CHANGE,
                diagnosis="No trade data available for review",
                win_rate=0.0,
                consecutive_sl=0,
            )

        if "realized_pnl" not in trades.columns:
            return ReviewResult(
                action=ReviewAction.NO_CHANGE,
                diagnosis="Trade data missing P&L column",
                win_rate=0.0,
                consecutive_sl=0,
            )

        total = len(trades)
        wins = len(trades[trades["realized_pnl"] > 0])
        win_rate = (wins / total * 100) if total > 0 else 0.0

        consecutive_sl = self._count_consecutive_sl(trades)

        if win_rate < MIN_WINRATE_THRESHOLD and total >= 20:
            failing = self._identify_failing_params(observation)
            if win_rate < 25:
                return ReviewResult(
                    action=ReviewAction.LOGIC_RECONSTRUCT,
                    diagnosis=f"Win rate critically low ({win_rate:.1f}%), strategy logic likely invalid for current regime",
                    win_rate=win_rate,
                    consecutive_sl=consecutive_sl,
                    failing_params=failing,
                )
            return ReviewResult(
                action=ReviewAction.PARAM_TUNE,
                diagnosis=f"Win rate below threshold ({win_rate:.1f}% < {MIN_WINRATE_THRESHOLD}%), parameter tuning recommended",
                win_rate=win_rate,
                consecutive_sl=consecutive_sl,
                failing_params=failing,
            )

        if consecutive_sl >= CONSECUTIVE_SL_TRIGGER:
            return ReviewResult(
                action=ReviewAction.PARAM_TUNE,
                diagnosis=f"{consecutive_sl} consecutive max stop-losses detected, risk of systematic drawdown",
                win_rate=win_rate,
                consecutive_sl=consecutive_sl,
            )

        return ReviewResult(
            action=ReviewAction.NO_CHANGE,
            diagnosis=f"Strategy performing within parameters (win rate: {win_rate:.1f}%)",
            win_rate=win_rate,
            consecutive_sl=consecutive_sl,
        )

    def _count_consecutive_sl(self, trades) -> int:
        if trades.empty or "realized_pnl" not in trades.columns:
            return 0
        consecutive = 0
        for _, row in trades.iloc[::-1].iterrows():
            if row["realized_pnl"] < 0:
                consecutive += 1
            else:
                break
        return consecutive

    def _identify_failing_params(self, observation: ObservationData) -> list[str]:
        failing = []
        metrics = observation.performance_metrics
        if metrics:
            if metrics.get("avg_loss_pct", 0) > metrics.get("avg_win_pct", 1) * 1.5:
                failing.append("atr_stop_mult")
            if metrics.get("win_rate", 100) < 30:
                failing.append("rsi_overbought")
                failing.append("rsi_oversold")
        return failing
