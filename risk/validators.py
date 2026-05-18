from config.risk_constants import MIN_RISK_REWARD_RATIO
from core.models import Signal


def validate_risk_reward(signal: Signal) -> bool:
    risk = signal.risk_distance
    if risk <= 0:
        return False
    return signal.risk_reward_ratio >= MIN_RISK_REWARD_RATIO


def validate_stop_loss_distance(signal: Signal) -> bool:
    return signal.risk_distance > 0


def validate_take_profit_distance(signal: Signal) -> bool:
    return signal.reward_distance > 0
