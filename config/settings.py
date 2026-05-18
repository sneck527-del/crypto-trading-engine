from pydantic_settings import BaseSettings


class TradingSettings(BaseSettings):
    # Exchange
    exchange_id: str = "okx"
    exchange_sandbox: bool = True
    exchange_default_type: str = "swap"
    exchange_proxy: str = "http://127.0.0.1:7890"

    # Trading
    symbols: list[str] = ["BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT"]
    timeframe: str = "5m"
    leverage: int = 1

    # Timing
    scan_interval_seconds: int = 300        # 5 minutes (one candle)
    micro_review_interval_seconds: int = 1200  # 20 minutes
    daily_summary_hour: int = 0             # UTC

    # Data
    history_days: int = 365
    candle_limit: int = 100

    # Strategy
    default_strategy_version: str = "v9"

    # Risk (tunable limits — hard limits are in risk_constants.py)
    max_concurrent_positions: int = 3

    # Evolution
    evolution_enabled: bool = True
    backtest_min_trades: int = 50
    backtest_history_days: int = 365

    # Performance
    risk_free_rate: float = 0.04

    # UI
    tui_enabled: bool = True

    # Logging
    log_level: str = "INFO"
    log_to_file: bool = True
    log_dir: str = "logs"

    # Paths
    data_dir: str = "data_files"

    model_config = {"env_file": ".env", "env_prefix": "CTE_"}
