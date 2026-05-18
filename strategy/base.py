from abc import ABC, abstractmethod
from typing import Optional

import pandas as pd

from core.models import Signal


class StrategyBase(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def version(self) -> str: ...

    @abstractmethod
    def generate_signal(self, df: pd.DataFrame, equity: float, symbol: str) -> Optional[Signal]:
        """Analyze OHLCV + indicators DataFrame. Return Signal or None."""
        ...

    @abstractmethod
    def required_lookback(self) -> int:
        """Minimum number of candles needed before generating signals."""
        ...

    @abstractmethod
    def describe(self) -> str:
        """Human-readable description of this strategy's logic."""
        ...

    @abstractmethod
    def get_params(self) -> dict:
        """Return current tunable parameters."""
        ...

    @abstractmethod
    def set_params(self, params: dict) -> None:
        """Set tunable parameters. Must validate against PARAM_BOUNDS."""
        ...

    @property
    @abstractmethod
    def param_bounds(self) -> dict:
        """Return parameter bounds for evolution: {param_name: (min, max)}."""
        ...
