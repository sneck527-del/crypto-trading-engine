from config.risk_constants import (
    PER_TRADE_MAX_RISK_PCT,
    SL_MIN_PCT,
    TP_MIN_PCT,
    CONSECUTIVE_LOSS_2_SCALE,
    CONSECUTIVE_LOSS_3_SCALE,
)


def calculate_position_size(entry_price: float, stop_loss: float, equity: float,
                           consecutive_losses: int = 0,
                           risk_pct: float | None = None) -> float:
    risk_distance = abs(entry_price - stop_loss)
    if risk_distance <= 0:
        return 0.0
    effective_risk = risk_pct if risk_pct is not None else PER_TRADE_MAX_RISK_PCT
    max_risk_amount = equity * (effective_risk / 100)
    position_size = max_risk_amount / risk_distance
    if consecutive_losses >= 3:
        position_size *= CONSECUTIVE_LOSS_3_SCALE
    elif consecutive_losses >= 2:
        position_size *= CONSECUTIVE_LOSS_2_SCALE
    return position_size


def floor_stop_loss(entry_price: float, atr_stop: float) -> float:
    min_distance = entry_price * (SL_MIN_PCT / 100)
    distance = max(atr_stop, min_distance)
    return entry_price - distance


def floor_take_profit(entry_price: float, atr_take: float) -> float:
    min_distance = entry_price * (TP_MIN_PCT / 100)
    distance = max(atr_take, min_distance)
    return entry_price + distance


def calculate_risk_amount(entry_price: float, stop_loss: float, position_size: float) -> float:
    return abs(entry_price - stop_loss) * position_size


def validate_position_size(entry_price: float, stop_loss: float, position_size: float, equity: float) -> bool:
    risk_amount = calculate_risk_amount(entry_price, stop_loss, position_size)
    max_risk = equity * (PER_TRADE_MAX_RISK_PCT / 100)
    return risk_amount <= max_risk
