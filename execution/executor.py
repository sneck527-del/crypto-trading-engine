import logging
from datetime import datetime, timezone
from typing import Optional

from core.exceptions import RiskViolationError, OrderExecutionError
from core.models import Signal, Trade, TradeStatus, TradeSide, Position, RiskApproval
from execution.exchange_adapter import ExchangeAdapter
from execution.order_manager import OrderManager
from risk.manager import RiskManager

logger = logging.getLogger(__name__)


class TradeExecutor:
    def __init__(self, adapter: ExchangeAdapter, risk_manager: RiskManager, order_manager: OrderManager | None = None):
        self._adapter = adapter
        self._risk = risk_manager
        self._orders = order_manager or OrderManager()

    async def process_signal(self, signal: Signal, equity: float) -> Trade:
        approval = await self._risk.validate_signal(signal, equity)
        if not approval.approved:
            return Trade(
                trade_id=self._make_trade_id(signal),
                signal=signal,
                position_size=0.0,
                status=TradeStatus.REJECTED,
                rejection_reason=approval.rejection_reason,
            )

        return await self._execute_approved(signal, approval, equity)

    async def _execute_approved(self, signal: Signal, approval: RiskApproval, equity: float) -> Trade:
        trade_id = self._make_trade_id(signal)
        side = "buy" if signal.side == TradeSide.LONG else "sell"

        try:
            await self._adapter.set_leverage(1, signal.symbol)
            pos_side = "long" if signal.side == TradeSide.LONG else "short"
            order = await self._adapter.create_market_order(
                symbol=signal.symbol,
                side=side,
                amount=approval.position_size,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                pos_side=pos_side,
            )

            fill_price = signal.entry_price
            if order and "average" in order and order["average"]:
                fill_price = float(order["average"])
            elif order and "price" in order and order["price"]:
                fill_price = float(order["price"])

            position = Position(
                symbol=signal.symbol,
                side=signal.side,
                entry_price=fill_price,
                position_size=approval.position_size,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                entry_time=datetime.now(timezone.utc),
                trailing_activation_pct=signal.trailing_activation_pct,
                trailing_distance_pct=signal.trailing_distance_pct,
            )
            self._orders.add_position(position)
            self._risk.register_open_position(signal.symbol)

            return Trade(
                trade_id=trade_id,
                signal=signal,
                position_size=approval.position_size,
                status=TradeStatus.OPEN,
                entry_time=datetime.now(timezone.utc),
            )

        except OrderExecutionError as e:
            logger.error(f"Order execution failed: {e}")
            return Trade(
                trade_id=trade_id,
                signal=signal,
                position_size=approval.position_size,
                status=TradeStatus.REJECTED,
                rejection_reason=None,
            )

    def _make_trade_id(self, signal: Signal) -> str:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        return f"{signal.symbol.replace('/', '').replace(':', '')}_{signal.side.value}_{ts}"
