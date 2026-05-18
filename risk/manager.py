import asyncio
import logging
from typing import Optional

from config.risk_constants import (
    DAILY_MAX_LOSS_PCT,
    PER_TRADE_MAX_RISK_PCT,
    MIN_RISK_REWARD_RATIO,
    SL_MIN_PCT,
    TP_MIN_PCT,
)
from core.models import Signal, RiskApproval, RejectionReason, TradeSide
from risk.validators import validate_risk_reward
from risk.position_sizer import calculate_position_size, validate_position_size, floor_stop_loss, floor_take_profit
from risk.circuit_breaker import CircuitBreaker
from risk.correlation_filter import CorrelationFilter

logger = logging.getLogger(__name__)


class RiskManager:
    def __init__(self, max_concurrent_positions: int = 3, state_dir: str = "data_files",
                 correlation_filter: CorrelationFilter | None = None):
        self._lock = asyncio.Lock()
        self._circuit_breaker = CircuitBreaker(state_dir)
        self._max_concurrent_positions = max_concurrent_positions
        self._open_position_symbols: set[str] = set()
        self._correlation_filter = correlation_filter or CorrelationFilter()
        self._consecutive_losses: int = 0

    @property
    def circuit_breaker(self) -> CircuitBreaker:
        return self._circuit_breaker

    def initialize_daily(self, equity: float) -> None:
        self._circuit_breaker.initialize_daily(equity)

    async def validate_signal(self, signal: Signal, equity: float) -> RiskApproval:
        async with self._lock:
            if self._circuit_breaker.is_cooling_period_active():
                logger.warning(f"Signal rejected: cooling period active until {self._circuit_breaker._cooling_until}")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.COOLING_PERIOD)

            if self._circuit_breaker.is_daily_limit_breached():
                self._circuit_breaker.activate_cooling_period()
                logger.warning("Signal rejected: daily loss limit breached, cooling period activated")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.DAILY_LOSS_LIMIT)

            if not validate_risk_reward(signal):
                logger.warning(f"Signal rejected: R:R {signal.risk_reward_ratio:.2f} below minimum {MIN_RISK_REWARD_RATIO}")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.INSUFFICIENT_RR)

            if signal.symbol in self._open_position_symbols:
                logger.warning(f"Signal rejected: already have position in {signal.symbol}")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.MAX_POSITIONS_REACHED)

            if len(self._open_position_symbols) >= self._max_concurrent_positions:
                logger.warning(f"Signal rejected: max concurrent positions ({self._max_concurrent_positions}) reached")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.MAX_POSITIONS_REACHED)

            position_size = calculate_position_size(signal.entry_price, signal.stop_loss, equity,
                                                    consecutive_losses=self._consecutive_losses,
                                                    risk_pct=signal.risk_pct)
            if position_size <= 0:
                logger.warning("Signal rejected: position size calculation returned 0")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.POSITION_TOO_LARGE)

            risk_amount = abs(signal.entry_price - signal.stop_loss) * position_size
            max_risk = equity * (PER_TRADE_MAX_RISK_PCT / 100)
            if risk_amount > max_risk * 1.001:
                logger.warning(f"Signal rejected: risk amount {risk_amount:.2f} exceeds max {max_risk:.2f}")
                return RiskApproval(approved=False, position_size=0.0, rejection_reason=RejectionReason.POSITION_TOO_LARGE)

            logger.info(f"Signal approved: {signal.symbol} {signal.side.value}, size={position_size:.6f}, risk={risk_amount:.2f}")
            return RiskApproval(approved=True, position_size=position_size, risk_amount=risk_amount)

    def register_open_position(self, symbol: str) -> None:
        self._open_position_symbols.add(symbol)

    def close_position(self, symbol: str, realized_pnl: float, equity: float) -> None:
        self._open_position_symbols.discard(symbol)
        self._circuit_breaker.update_pnl(realized_pnl, equity)
        if realized_pnl < 0:
            self._consecutive_losses += 1
        else:
            self._consecutive_losses = 0

    def reset_daily(self) -> None:
        self._circuit_breaker.reset_daily()

    def save_state(self) -> None:
        self._circuit_breaker.save_state()

    def load_state(self) -> None:
        self._circuit_breaker.load_state()
