import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from config.risk_constants import (
    DAILY_MAX_LOSS_PCT,
    PER_TRADE_MAX_RISK_PCT,
    COOLING_PERIOD_HOURS,
    CONSECUTIVE_SL_TRIGGER,
)


class CircuitBreaker:
    def __init__(self, state_dir: str = "data_files"):
        self._state_dir = Path(state_dir)
        self._daily_pnl: float = 0.0
        self._daily_start_equity: Optional[float] = None
        self._cooling_until: Optional[datetime] = None
        self._consecutive_max_sl: int = 0
        self._trade_count: int = 0

    def initialize_daily(self, equity: float) -> None:
        if self._daily_start_equity is None:
            self._daily_start_equity = equity
            self._daily_pnl = 0.0

    def update_pnl(self, realized_pnl: float, equity: float) -> None:
        self._daily_pnl += realized_pnl
        self._trade_count += 1

        if self._daily_start_equity and realized_pnl < 0:
            max_sl_amount = self._daily_start_equity * (PER_TRADE_MAX_RISK_PCT / 100)
            if abs(realized_pnl) >= max_sl_amount * 0.95:
                self._consecutive_max_sl += 1
            else:
                self._consecutive_max_sl = 0
        elif realized_pnl > 0:
            self._consecutive_max_sl = 0

    def get_daily_pnl_pct(self) -> float:
        if not self._daily_start_equity or self._daily_start_equity <= 0:
            return 0.0
        return (self._daily_pnl / self._daily_start_equity) * 100

    def is_daily_limit_breached(self) -> bool:
        return self.get_daily_pnl_pct() <= -DAILY_MAX_LOSS_PCT

    def is_cooling_period_active(self) -> bool:
        if self._cooling_until is None:
            return False
        return datetime.now(timezone.utc) < self._cooling_until

    def activate_cooling_period(self) -> None:
        self._cooling_until = datetime.now(timezone.utc) + timedelta(hours=COOLING_PERIOD_HOURS)

    def should_trigger_evolution_review(self) -> bool:
        return self._consecutive_max_sl >= CONSECUTIVE_SL_TRIGGER

    def reset_daily(self) -> None:
        self._daily_pnl = 0.0
        self._consecutive_max_sl = 0
        self._trade_count = 0
        self._daily_start_equity = None

    def save_state(self) -> None:
        self._state_dir.mkdir(parents=True, exist_ok=True)
        state = {
            "daily_pnl": self._daily_pnl,
            "daily_start_equity": self._daily_start_equity,
            "cooling_until": self._cooling_until.isoformat() if self._cooling_until else None,
            "consecutive_max_sl": self._consecutive_max_sl,
            "trade_count": self._trade_count,
        }
        filepath = self._state_dir / "daily_pnl.json"
        tmp = filepath.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(state, f, indent=2)
        filepath.unlink(missing_ok=True)
        tmp.rename(filepath)

    def load_state(self) -> None:
        filepath = self._state_dir / "daily_pnl.json"
        if not filepath.exists():
            return
        with open(filepath) as f:
            state = json.load(f)
        self._daily_pnl = state.get("daily_pnl", 0.0)
        self._daily_start_equity = state.get("daily_start_equity")
        cooling = state.get("cooling_until")
        self._cooling_until = datetime.fromisoformat(cooling) if cooling else None
        self._consecutive_max_sl = state.get("consecutive_max_sl", 0)
        self._trade_count = state.get("trade_count", 0)
