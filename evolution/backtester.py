from dataclasses import dataclass
from typing import Type

import pandas as pd

from backtest.engine import BacktestEngine, BacktestResult
from strategy.base import StrategyBase
from evolution.designer import CandidateStrategy


@dataclass
class BacktestComparison:
    passed: bool
    current_result: BacktestResult
    candidate_result: BacktestResult
    reason: str


class EvolutionBacktester:
    def __init__(self, engine: BacktestEngine | None = None):
        self._engine = engine or BacktestEngine()

    def compare(
        self,
        candidate: CandidateStrategy,
        current_strategy: StrategyBase,
        data: pd.DataFrame,
        symbol: str,
    ) -> BacktestComparison:
        current_result = self._engine.run(current_strategy, data, symbol)

        candidate_instance = candidate.strategy_class(**candidate.params)
        candidate_result = self._engine.run(candidate_instance, data, symbol)

        if candidate_result.total_trades < 10:
            return BacktestComparison(
                passed=False,
                current_result=current_result,
                candidate_result=candidate_result,
                reason=f"Candidate has too few trades ({candidate_result.total_trades})",
            )

        improvements = []
        regressions = []

        if candidate_result.win_rate > current_result.win_rate:
            improvements.append(f"win_rate: {current_result.win_rate:.1f}% -> {candidate_result.win_rate:.1f}%")
        elif candidate_result.win_rate < current_result.win_rate:
            regressions.append(f"win_rate: {current_result.win_rate:.1f}% -> {candidate_result.win_rate:.1f}%")

        if candidate_result.sharpe_ratio > current_result.sharpe_ratio:
            improvements.append(f"sharpe: {current_result.sharpe_ratio:.2f} -> {candidate_result.sharpe_ratio:.2f}")
        elif candidate_result.sharpe_ratio < current_result.sharpe_ratio * 0.9:
            regressions.append(f"sharpe: {current_result.sharpe_ratio:.2f} -> {candidate_result.sharpe_ratio:.2f}")

        if candidate_result.max_drawdown_pct < current_result.max_drawdown_pct:
            improvements.append(f"max_dd: {current_result.max_drawdown_pct:.2f}% -> {candidate_result.max_drawdown_pct:.2f}%")
        elif candidate_result.max_drawdown_pct > current_result.max_drawdown_pct * 1.2:
            regressions.append(f"max_dd: {current_result.max_drawdown_pct:.2f}% -> {candidate_result.max_drawdown_pct:.2f}%")

        passed = len(improvements) > 0 and len(regressions) == 0
        reason = f"Improvements: {improvements}. Regressions: {regressions}" if improvements or regressions else "No change"

        return BacktestComparison(
            passed=passed,
            current_result=current_result,
            candidate_result=candidate_result,
            reason=reason,
        )
