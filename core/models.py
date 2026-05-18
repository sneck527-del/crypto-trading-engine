from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class TradeSide(Enum):
    LONG = "long"
    SHORT = "short"


class TradeStatus(Enum):
    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    REJECTED = "rejected"


class RejectionReason(Enum):
    INSUFFICIENT_RR = "insufficient_rr"
    POSITION_TOO_LARGE = "position_too_large"
    DAILY_LOSS_LIMIT = "daily_loss_limit"
    COOLING_PERIOD = "cooling_period"
    MAX_POSITIONS_REACHED = "max_positions_reached"
    CORRELATION_FILTER = "correlation_filter"


class StopLossClassification(Enum):
    SYSTEMATIC_WEAR = "systematic_wear"
    LOGICAL_FAILURE = "logical_failure"


@dataclass
class Signal:
    timestamp: datetime
    symbol: str
    side: TradeSide
    entry_price: float
    stop_loss: float
    take_profit: float
    strategy_name: str
    strategy_version: str
    indicator_values: dict = field(default_factory=dict)
    reasoning: str = ""
    risk_pct: Optional[float] = None
    trailing_activation_pct: Optional[float] = None
    trailing_distance_pct: Optional[float] = None

    @property
    def risk_distance(self) -> float:
        return abs(self.entry_price - self.stop_loss)

    @property
    def reward_distance(self) -> float:
        return abs(self.take_profit - self.entry_price)

    @property
    def risk_reward_ratio(self) -> float:
        risk = self.risk_distance
        return self.reward_distance / risk if risk > 0 else 0.0


@dataclass
class RiskApproval:
    approved: bool
    position_size: float
    rejection_reason: Optional[RejectionReason] = None
    risk_amount: float = 0.0


@dataclass
class Trade:
    trade_id: str
    signal: Signal
    position_size: float
    status: TradeStatus
    rejection_reason: Optional[RejectionReason] = None
    entry_time: Optional[datetime] = None
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    realized_pnl: Optional[float] = None
    realized_pnl_pct: Optional[float] = None
    sl_classification: Optional[StopLossClassification] = None

    @property
    def is_closed(self) -> bool:
        return self.status == TradeStatus.CLOSED

    @property
    def is_winner(self) -> bool:
        return self.is_closed and (self.realized_pnl or 0) > 0


@dataclass
class Position:
    symbol: str
    side: TradeSide
    entry_price: float
    position_size: float
    stop_loss: float
    take_profit: float
    entry_time: datetime
    unrealized_pnl: float = 0.0
    trailing_stop_price: Optional[float] = None
    peak_price: Optional[float] = None
    trailing_activation_pct: Optional[float] = None
    trailing_distance_pct: Optional[float] = None


@dataclass
class PerformanceMetrics:
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    max_drawdown: float
    max_drawdown_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    period_start: datetime
    period_end: datetime
    equity_curve: list[float] = field(default_factory=list)
