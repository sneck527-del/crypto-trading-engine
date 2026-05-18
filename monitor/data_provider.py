from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from core.models import TradeSide
from data.storage import read_csv

if TYPE_CHECKING:
    from core.engine import MainEngine


class DashboardDataProvider:
    def __init__(self, engine: MainEngine):
        self._engine = engine

    async def get_balance_info(self) -> dict:
        balance = await self._engine.fetch_current_balance()
        usdt = balance.get("USDT", {})
        if isinstance(usdt, dict):
            total = float(usdt.get("total", 0))
            free = float(usdt.get("free", 0))
            used = float(usdt.get("used", 0))
        else:
            total = free = float(usdt) if usdt else 0
            used = 0
        return {
            "total": total,
            "free": free,
            "used": used,
            "daily_pnl": self._engine.daily_pnl,
            "daily_pnl_pct": self._engine.daily_pnl_pct,
            "open_positions": self._engine.order_manager.open_position_count,
            "max_positions": self._engine.settings.max_concurrent_positions,
        }

    async def get_positions_data(self) -> list[dict]:
        positions = self._engine.order_manager.get_all_positions()
        result = []
        for symbol, pos in positions.items():
            try:
                ticker = await self._engine.adapter.fetch_ticker(symbol) if self._engine.adapter else None
                current_price = ticker.get("last", pos.entry_price) if ticker else pos.entry_price
            except Exception:
                current_price = pos.entry_price
            if pos.side == TradeSide.LONG:
                unrealized = (current_price - pos.entry_price) * pos.position_size
            else:
                unrealized = (pos.entry_price - current_price) * pos.position_size
            result.append({
                "symbol": symbol,
                "side": pos.side.value,
                "entry_price": pos.entry_price,
                "current_price": current_price,
                "size": pos.position_size,
                "stop_loss": pos.stop_loss,
                "take_profit": pos.take_profit,
                "trailing_stop": pos.trailing_stop_price,
                "unrealized_pnl": unrealized,
            })
        return result

    def get_trade_history(self, limit: int = 20) -> list[dict]:
        df = read_csv(Path("data_files/trade_history.csv"))
        if df.empty:
            return []
        recent = df.tail(limit)
        return recent.to_dict("records")

    def get_engine_status(self) -> dict:
        remaining = 0
        if self._engine.last_scan_time:
            elapsed = (datetime.now(timezone.utc) - self._engine.last_scan_time).total_seconds()
            remaining = max(0, self._engine.settings.scan_interval_seconds - int(elapsed))
        return {
            "strategy_version": self._engine.active_strategy_version,
            "scan_remaining_seconds": remaining,
            "is_running": self._engine.is_running,
            "is_sandbox": self._engine.settings.exchange_sandbox,
            "scan_interval": self._engine.settings.scan_interval_seconds,
        }
