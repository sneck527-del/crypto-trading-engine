from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class TradeRecord(BaseModel):
    trade_id: str
    timestamp: str
    symbol: str
    side: str
    entry_price: float
    stop_loss: float
    take_profit: float
    position_size: float
    status: str
    exit_price: Optional[float] = None
    realized_pnl: Optional[float] = None
    realized_pnl_pct: Optional[float] = None
    strategy_name: str
    strategy_version: str
    sl_classification: Optional[str] = None


class EngineState(BaseModel):
    active_strategy_version: str = "v1"
    daily_start_equity: Optional[float] = None
    daily_pnl: float = 0.0
    cooling_until: Optional[str] = None
    consecutive_max_sl: int = 0
    last_scan_time: Optional[str] = None
    last_micro_review: Optional[str] = None
    last_daily_summary: Optional[str] = None
    open_positions: list[dict] = []


class DailyPnl(BaseModel):
    date: str
    start_equity: float
    current_pnl: float
    current_pnl_pct: float
    trades_count: int
