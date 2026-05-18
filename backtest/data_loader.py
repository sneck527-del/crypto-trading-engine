from pathlib import Path
from typing import Optional

import logging

import pandas as pd

from data.validation import validate_ohlcv

logger = logging.getLogger(__name__)


def load_historical_parquet(symbol: str, timeframe: str = "5m", data_dir: str = "data_files/historical") -> Optional[pd.DataFrame]:
    safe_name = symbol.replace("/", "_").replace(":", "_")
    filepath = Path(data_dir) / f"{safe_name}_{timeframe}.parquet"
    if not filepath.exists():
        return None
    df = pd.read_parquet(filepath)
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df.set_index("timestamp") if df.index.name != "timestamp" else df
    result = validate_ohlcv(df)
    if not result.is_valid:
        logger.warning(f"Data validation failed for {symbol}: {result.warnings}")
        return None
    if result.warnings:
        logger.info(f"Data validation warnings for {symbol}: {result.warnings}")
    return result.cleaned_df


def load_historical_csv(symbol: str, timeframe: str = "5m", data_dir: str = "data_files/historical") -> Optional[pd.DataFrame]:
    safe_name = symbol.replace("/", "_").replace(":", "_")
    filepath = Path(data_dir) / f"{safe_name}_{timeframe}.csv"
    if not filepath.exists():
        return None
    df = pd.read_csv(filepath, parse_dates=["timestamp"], index_col="timestamp")
    result = validate_ohlcv(df)
    if not result.is_valid:
        logger.warning(f"Data validation failed for {symbol}: {result.warnings}")
        return None
    if result.warnings:
        logger.info(f"Data validation warnings for {symbol}: {result.warnings}")
    return result.cleaned_df


def list_available_data(data_dir: str = "data_files/historical") -> list[Path]:
    path = Path(data_dir)
    if not path.exists():
        return []
    return list(path.glob("*.parquet")) + list(path.glob("*.csv"))
