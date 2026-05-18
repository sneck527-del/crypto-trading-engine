"""OHLCV data validation and cleaning.

Validates required columns, OHLCV consistency, handles NaN and small gaps."""

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

REQUIRED_OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]
DEFAULT_MAX_NAN_PCT = 0.05
DEFAULT_MAX_GAP_PCT = 0.02


@dataclass
class ValidationResult:
    is_valid: bool
    warnings: list[str] = field(default_factory=list)
    cleaned_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    rows_removed: int = 0
    rows_filled: int = 0


def validate_ohlcv(
    df: pd.DataFrame,
    required_columns: list[str] | None = None,
    max_nan_pct: float = DEFAULT_MAX_NAN_PCT,
    max_gap_pct: float = DEFAULT_MAX_GAP_PCT,
) -> ValidationResult:
    warnings: list[str] = []
    required = required_columns or REQUIRED_OHLCV_COLUMNS

    if df.empty:
        return ValidationResult(is_valid=False, warnings=["DataFrame is empty"], cleaned_df=df)

    missing = _check_required_columns(df, required)
    if missing:
        return ValidationResult(is_valid=False, warnings=[f"Missing columns: {missing}"], cleaned_df=df)

    integrity_warnings = _check_ohlcv_integrity(df)
    warnings.extend(integrity_warnings)

    df, nan_warnings, rows_removed, rows_filled = _handle_nan(df, required, max_nan_pct)
    warnings.extend(nan_warnings)

    df, gap_warnings, gap_filled = _fill_small_gaps(df, max_gap_pct)
    warnings.extend(gap_warnings)
    rows_filled += gap_filled

    is_valid = not any("reject" in w.lower() for w in warnings)
    return ValidationResult(
        is_valid=is_valid,
        warnings=warnings,
        cleaned_df=df,
        rows_removed=rows_removed,
        rows_filled=rows_filled,
    )


def _check_required_columns(df: pd.DataFrame, required: list[str]) -> list[str]:
    missing = [col for col in required if col not in df.columns]
    if missing:
        logger.warning(f"Missing required columns: {missing}")
    return missing


def _check_ohlcv_integrity(df: pd.DataFrame) -> list[str]:
    warnings: list[str] = []
    high_violations = (df["high"] < df[["open", "close"]].max(axis=1)).sum()
    low_violations = (df["low"] > df[["open", "close"]].min(axis=1)).sum()
    if high_violations > 0:
        warnings.append(f"High < max(open,close) in {high_violations} rows")
    if low_violations > 0:
        warnings.append(f"Low > min(open,close) in {low_violations} rows")
    return warnings


def _handle_nan(
    df: pd.DataFrame, required: list[str], max_nan_pct: float
) -> tuple[pd.DataFrame, list[str], int, int]:
    warnings: list[str] = []
    total_rows = len(df)

    nan_counts = df[required].isna().sum()
    max_nan_col = nan_counts.max()
    max_nan_pct_actual = max_nan_col / total_rows if total_rows > 0 else 0

    if max_nan_pct_actual > max_nan_pct * 3:
        warnings.append(f"REJECT: NaN ratio {max_nan_pct_actual:.1%} exceeds 3x threshold")
        return df, warnings, 0, 0

    rows_before = len(df)
    df = df.dropna(subset=required)
    rows_removed = rows_before - len(df)

    if max_nan_pct_actual > max_nan_pct:
        warnings.append(f"NaN ratio {max_nan_pct_actual:.1%} exceeds threshold {max_nan_pct:.1%}, dropped {rows_removed} rows")
    elif rows_removed > 0:
        warnings.append(f"Dropped {rows_removed} rows with NaN in required columns")

    remaining_nan = df.isna().sum().sum()
    rows_filled = 0
    if remaining_nan > 0:
        df = df.ffill().bfill()
        rows_filled = int(remaining_nan)
        warnings.append(f"Forward/back-filled {rows_filled} remaining NaN values")

    return df, warnings, rows_removed, rows_filled


def _fill_small_gaps(df: pd.DataFrame, max_gap_pct: float) -> tuple[pd.DataFrame, list[str], int]:
    warnings: list[str] = []
    if not isinstance(df.index, pd.DatetimeIndex) or len(df) < 2:
        return df, warnings, 0

    diffs = df.index.to_series().diff().dropna()
    if diffs.empty:
        return df, warnings, 0

    median_diff = diffs.median()
    if pd.isna(median_diff) or median_diff.total_seconds() == 0:
        return df, warnings, 0

    large_gaps = diffs[diffs > median_diff * (1 + max_gap_pct * 100)]
    if len(large_gaps) > len(df) * max_gap_pct:
        warnings.append(f"REJECT: {len(large_gaps)} large timestamp gaps detected ({len(large_gaps)/len(df):.1%} of data)")
        return df, warnings, 0

    if len(large_gaps) > 0:
        warnings.append(f"{len(large_gaps)} timestamp gaps detected, forward-filling small gaps")
        full_index = pd.date_range(start=df.index.min(), end=df.index.max(), freq=median_diff)
        df = df.reindex(full_index).ffill()
        return df, warnings, len(large_gaps)

    return df, warnings, 0
