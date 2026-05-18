import logging
from datetime import datetime, timezone
from typing import Optional

from core.models import Position, TradeSide

logger = logging.getLogger(__name__)


class OrderManager:
    def __init__(self):
        self._open_orders: dict[str, dict] = {}
        self._positions: dict[str, Position] = {}

    def register_order(self, order_id: str, symbol: str, side: str, amount: float, price: float, order_info: dict) -> None:
        self._open_orders[order_id] = {
            "symbol": symbol,
            "side": side,
            "amount": amount,
            "price": price,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "info": order_info,
        }
        logger.info(f"Order registered: {order_id} {side} {amount} {symbol} @ {price}")

    def confirm_fill(self, order_id: str, fill_price: float, fill_amount: float) -> Optional[dict]:
        order = self._open_orders.pop(order_id, None)
        if not order:
            logger.warning(f"Order {order_id} not found in open orders")
            return None
        order["fill_price"] = fill_price
        order["fill_amount"] = fill_amount
        order["filled_at"] = datetime.now(timezone.utc).isoformat()
        return order

    def add_position(self, position: Position) -> None:
        self._positions[position.symbol] = position
        logger.info(f"Position opened: {position.symbol} {position.side.value} size={position.position_size}")

    def remove_position(self, symbol: str) -> Optional[Position]:
        pos = self._positions.pop(symbol, None)
        if pos:
            logger.info(f"Position closed: {symbol}")
        return pos

    def get_position(self, symbol: str) -> Optional[Position]:
        return self._positions.get(symbol)

    def get_all_positions(self) -> dict[str, Position]:
        return dict(self._positions)

    @property
    def open_position_count(self) -> int:
        return len(self._positions)

    @property
    def has_open_orders(self) -> bool:
        return len(self._open_orders) > 0
