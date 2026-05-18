"""Pairwise return correlation filter for risk management.

Prevents opening positions that are highly correlated with existing open positions,
reducing portfolio concentration risk."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class CorrelationFilter:
    def __init__(self, threshold: float = 0.7, lookback: int = 100, cache_ttl_minutes: int = 15):
        self._threshold = threshold
        self._lookback = lookback
        self._cache: dict[tuple[str, str], float] = {}
        self._cache_time: Optional[datetime] = None
        self._cache_ttl = timedelta(minutes=cache_ttl_minutes)
        self._symbols: list[str] = []

    def update(self, price_data: dict[str, pd.Series]) -> None:
        """Compute pairwise Pearson correlation from close-price percentage returns.
        Caches the full matrix for cache_ttl minutes."""
        if not price_data:
            return

        self._symbols = sorted(price_data.keys())
        returns: dict[str, pd.Series] = {}
        for sym, series in price_data.items():
            tail = series.iloc[-self._lookback:] if len(series) > self._lookback else series
            pct = tail.pct_change().dropna()
            if len(pct) < 10:
                continue
            returns[sym] = pct

        if len(returns) < 2:
            self._cache_time = datetime.now(timezone.utc)
            return

        self._cache.clear()
        symbols = sorted(returns.keys())
        for i, sym_a in enumerate(symbols):
            for sym_b in symbols[i:]:
                if sym_a == sym_b:
                    self._cache[(sym_a, sym_b)] = 1.0
                else:
                    aligned = returns[sym_a].align(returns[sym_b], join="inner")
                    if len(aligned[0]) < 10:
                        self._cache[(sym_a, sym_b)] = 0.0
                    else:
                        corr = aligned[0].corr(aligned[1])
                        self._cache[(sym_a, sym_b)] = corr if not np.isnan(corr) else 0.0
                    self._cache[(sym_b, sym_a)] = self._cache[(sym_a, sym_b)]

        self._cache_time = datetime.now(timezone.utc)
        logger.debug(f"Correlation matrix updated for {len(symbols)} symbols")

    def is_correlated(self, symbol: str, open_symbols: list[str]) -> bool:
        """Return True if `symbol` has correlation >= threshold with any symbol in open_symbols.
        Returns False (permissive) when cache is stale or missing."""
        if not open_symbols:
            return False

        if self._cache_time is None or datetime.now(timezone.utc) - self._cache_time > self._cache_ttl:
            return False

        for open_sym in open_symbols:
            corr = self._get_cached_correlation(symbol, open_sym)
            if corr is not None and abs(corr) >= self._threshold:
                return True

        return False

    def get_correlation(self, sym_a: str, sym_b: str) -> Optional[float]:
        """Return cached correlation between two symbols, or None."""
        return self._get_cached_correlation(sym_a, sym_b)

    def _get_cached_correlation(self, sym_a: str, sym_b: str) -> Optional[float]:
        if (sym_a, sym_b) in self._cache:
            return self._cache[(sym_a, sym_b)]
        if (sym_b, sym_a) in self._cache:
            return self._cache[(sym_b, sym_a)]
        return None

    @property
    def threshold(self) -> float:
        return self._threshold
