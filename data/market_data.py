import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from config.settings import TradingSettings
from data.storage import save_parquet, load_parquet


class MarketDataFeed:
    def __init__(self, exchange, settings: TradingSettings | None = None):
        self._exchange = exchange
        self._settings = settings or TradingSettings()
        self._cache: dict[str, pd.DataFrame] = {}
        self._cache_time: dict[str, datetime] = {}
        self._cache_ttl = timedelta(minutes=4)

    async def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str | None = None,
        limit: int = 100,
    ) -> pd.DataFrame:
        timeframe = timeframe or self._settings.timeframe
        ohlcv = await self._exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
        df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("timestamp", inplace=True)
        return df

    async def fetch_historical(
        self,
        symbol: str,
        timeframe: str | None = None,
        days: int = 365,
    ) -> pd.DataFrame:
        timeframe = timeframe or self._settings.timeframe
        since = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000)
        all_data = []
        current_since = since
        limit = 100

        while True:
            ohlcv = await self._exchange.fetch_ohlcv(symbol, timeframe, since=current_since, limit=limit)
            if not ohlcv:
                break
            all_data.extend(ohlcv)
            last_ts = ohlcv[-1][0]
            if last_ts <= current_since or len(ohlcv) < limit:
                break
            current_since = last_ts + 1
            await asyncio.sleep(self._exchange.rateLimit / 1000)

        df = pd.DataFrame(all_data, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.drop_duplicates(subset=["timestamp"], inplace=True)
        df.sort_values("timestamp", inplace=True)
        df.reset_index(drop=True, inplace=True)
        return df

    async def fetch_latest(self, symbol: str, timeframe: str | None = None) -> pd.DataFrame:
        now = datetime.now(timezone.utc)
        cached_time = self._cache_time.get(symbol)
        if cached_time and (now - cached_time) < self._cache_ttl and symbol in self._cache:
            return self._cache[symbol]

        tf = timeframe or self._settings.timeframe
        target_bars = 600

        # Fetch latest batch (max 300 per call on OKX)
        df = await self.fetch_ohlcv(symbol, tf, limit=300)

        # Fetch additional older batches to reach target_bars
        while len(df) < target_bars:
            earliest = int(df.index[0].timestamp() * 1000)
            older = await self._exchange.fetch_ohlcv(
                symbol, tf, since=earliest - 300 * 60 * 1000 * 5, limit=300,
            )
            if not older:
                break
            df_older = pd.DataFrame(
                older, columns=["timestamp", "open", "high", "low", "close", "volume"]
            )
            df_older["timestamp"] = pd.to_datetime(df_older["timestamp"], unit="ms", utc=True)
            df_older.set_index("timestamp", inplace=True)
            df = pd.concat([df_older, df]).drop_duplicates()
            df.sort_index(inplace=True)
            if len(older) < 300:
                break  # No more data available

        self._cache[symbol] = df
        self._cache_time[symbol] = now
        logger = __import__("logging").getLogger(__name__)
        logger.info(f"Fetched {len(df)} bars for {symbol}")
        return df

    async def fetch_balance(self) -> dict:
        balance = await self._exchange.fetch_balance()
        return balance

    async def close(self):
        await self._exchange.close()

    def save_historical(self, symbol: str, df: pd.DataFrame, data_dir: str = "data_files/historical") -> Path:
        safe_name = symbol.replace("/", "_").replace(":", "_")
        filepath = Path(data_dir) / f"{safe_name}_{self._settings.timeframe}.parquet"
        save_parquet(filepath, df)
        return filepath

    def load_historical(self, symbol: str, data_dir: str = "data_files/historical") -> Optional[pd.DataFrame]:
        safe_name = symbol.replace("/", "_").replace(":", "_")
        filepath = Path(data_dir) / f"{safe_name}_{self._settings.timeframe}.parquet"
        df = load_parquet(filepath)
        if df.empty:
            return None
        return df
