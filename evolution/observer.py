from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

from data.storage import read_csv


@dataclass
class ObservationData:
    recent_trades: pd.DataFrame
    total_trade_count: int
    current_volatility: dict  # symbol -> ATR value
    performance_metrics: dict


class Observer:
    def __init__(self, data_dir: str = "data_files"):
        self._data_dir = Path(data_dir)

    def observe(self, volatility: dict | None = None, metrics: dict | None = None) -> ObservationData:
        trades_df = read_csv(self._data_dir / "trade_history.csv")
        total = len(trades_df)

        return ObservationData(
            recent_trades=trades_df.tail(50) if total > 50 else trades_df,
            total_trade_count=total,
            current_volatility=volatility or {},
            performance_metrics=metrics or {},
        )
