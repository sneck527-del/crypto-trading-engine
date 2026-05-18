import asyncio
from collections import defaultdict
from typing import Any, Callable, Awaitable

from datetime import datetime
from core.models import Signal, Trade, RejectionReason
from dataclasses import dataclass
from typing import Optional


@dataclass
class SignalEvent:
    signal: Signal


@dataclass
class TradeEvent:
    trade: Trade


@dataclass
class RiskEvent:
    signal: Signal
    approved: bool
    reason: Optional[RejectionReason] = None


@dataclass
class PositionClosedEvent:
    symbol: str
    exit_price: float
    realized_pnl: float
    realized_pnl_pct: float
    exit_time: datetime
    trade: Trade


class EventBus:
    def __init__(self):
        self._handlers: dict[type, list[Callable[..., Awaitable]]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Callable[..., Awaitable]) -> None:
        self._handlers[event_type].append(handler)

    async def publish(self, event: Any) -> None:
        for handler in self._handlers.get(type(event), []):
            try:
                await handler(event)
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"Event handler error: {e}")
