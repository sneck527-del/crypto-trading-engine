import copy
import random
from dataclasses import dataclass
from typing import Type

from strategy.base import StrategyBase
from evolution.reviewer import ReviewResult, ReviewAction


@dataclass
class CandidateStrategy:
    strategy_class: Type[StrategyBase]
    params: dict
    expected_improvement: str
    param_changes: dict


class Designer:
    def design(self, review: ReviewResult, current_strategy: StrategyBase) -> CandidateStrategy | None:
        if review.action == ReviewAction.NO_CHANGE:
            return None

        current_params = current_strategy.get_params()
        bounds = current_strategy.param_bounds

        if review.action == ReviewAction.PARAM_TUNE:
            new_params = self._tune_params(current_params, bounds, review.failing_params)
            changes = {k: (current_params.get(k), v) for k, v in new_params.items() if current_params.get(k) != v}

            strategy_class = type(current_strategy)
            return CandidateStrategy(
                strategy_class=strategy_class,
                params=new_params,
                expected_improvement=f"Parameter tuning based on review: {review.diagnosis}",
                param_changes=changes,
            )

        if review.action == ReviewAction.LOGIC_RECONSTRUCT:
            new_params = self._conservative_params(current_params, bounds)
            changes = {k: (current_params.get(k), v) for k, v in new_params.items() if current_params.get(k) != v}

            strategy_class = type(current_strategy)
            return CandidateStrategy(
                strategy_class=strategy_class,
                params=new_params,
                expected_improvement=f"Conservative reconstruction: {review.diagnosis}",
                param_changes=changes,
            )

        return None

    def _tune_params(self, current: dict, bounds: dict, failing: list[str]) -> dict:
        new = dict(current)
        for param, value in current.items():
            if param in bounds and (not failing or param in failing):
                lo, hi = bounds[param]
                if isinstance(value, int):
                    step = max(1, int((hi - lo) * 0.2))
                    new_val = value + random.choice([-step, step])
                    new[param] = int(max(lo, min(hi, new_val)))
                elif isinstance(value, float):
                    step = (hi - lo) * 0.2
                    new_val = value + random.choice([-step, step])
                    new[param] = round(max(lo, min(hi, new_val)), 4)
        return new

    def _conservative_params(self, current: dict, bounds: dict) -> dict:
        new = dict(current)
        defaults = {
            "bb_period": 20,
            "bb_std": 2.0,
            "keltner_period": 20,
            "keltner_atr_mult": 1.5,
            "rsi_period": 14,
            "rsi_overbought": 70,
            "rsi_oversold": 30,
            "atr_period": 14,
            "atr_stop_mult": 2.0,
            "ema_fast": 12,
            "ema_slow": 26,
            "volume_sma_period": 20,
            "squeeze_threshold": 0.02,
        }
        for key, default in defaults.items():
            if key in bounds:
                lo, hi = bounds[key]
                new[key] = type(default)(max(lo, min(hi, default)))
        return new
