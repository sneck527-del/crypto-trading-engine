"""Fetch 1 year of 5-minute historical data from OKX for BTC, ETH, SOL.

Usage:
    Set API credentials via keyring first:
        keyring set crypto-engine okx_api_key YOUR_KEY
        keyring set crypto-engine okx_api_secret YOUR_SECRET
        keyring set crypto-engine okx_passphrase YOUR_PASSPHRASE

    Then run:
        python fetch_data.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config.settings import TradingSettings
from data.market_data import MarketDataFeed
from execution.exchange_adapter import ExchangeAdapter
from security.secrets import SecretsManager


async def main():
    settings = TradingSettings()
    print(f"Exchange: {settings.exchange_id} (sandbox={settings.exchange_sandbox})")
    print(f"Timeframe: {settings.timeframe}")
    print(f"History: {settings.history_days} days")
    print(f"Symbols: {settings.symbols}")
    print()

    adapter = ExchangeAdapter(settings)
    try:
        api_key = SecretsManager.get(f"{settings.exchange_id}_api_key")
        api_secret = SecretsManager.get(f"{settings.exchange_id}_api_secret")
        passphrase = SecretsManager.get(f"{settings.exchange_id}_passphrase")
    except Exception as e:
        print(f"ERROR: {e}")
        print("Set credentials first:")
        print("  keyring set crypto-engine okx_api_key YOUR_KEY")
        print("  keyring set crypto-engine okx_api_secret YOUR_SECRET")
        print("  keyring set crypto-engine okx_passphrase YOUR_PASSPHRASE")
        return

    await adapter.connect(api_key, api_secret, passphrase)
    feed = MarketDataFeed(adapter.exchange, settings)

    for symbol in settings.symbols:
        print(f"Fetching {settings.history_days} days of {settings.timeframe} data for {symbol}...")
        try:
            df = await feed.fetch_historical(symbol, days=settings.history_days)
            if df.empty:
                print(f"  No data received for {symbol}")
                continue

            filepath = feed.save_historical(symbol, df)
            print(f"  Saved {len(df)} rows to {filepath}")
            print(f"  Date range: {df['timestamp'].iloc[0]} -> {df['timestamp'].iloc[-1]}")
            print(f"  Columns: {list(df.columns)}")
            print()
        except Exception as e:
            print(f"  ERROR fetching {symbol}: {e}")
            import traceback
            traceback.print_exc()

    await adapter.close()
    print("Done!")


if __name__ == "__main__":
    asyncio.run(main())
