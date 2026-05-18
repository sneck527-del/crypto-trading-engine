# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```powershell
pip install -e .                    # Install package (editable)
pip install -e ".[dev]"             # Install dev dependencies (pytest, pytest-asyncio, pytest-cov)
pytest                              # Run all tests
pytest -v                           # Verbose
pytest --cov=.                      # With coverage
pytest tests/test_indicators.py     # Single file
pytest -k "test_func_name"          # Single test
python main.py trade --sandbox      # Start live/paper trading
python main.py trade --no-tui       # Headless mode
python main.py backtest             # Run backtest
python main.py backtest --symbol BTC/USDT:USDT  # Backtest single symbol
python main.py fetch                # Fetch historical data from OKX
python main.py report               # Generate performance report
python main.py monitor              # Standalone TUI monitor
```

## Project Architecture

Autonomous crypto quantitative trading engine with a built-in strategy evolution loop. The engine runs live (via CCXT async), scans symbols every 5 minutes, generates trading signals, manages positions with trailing stops, and autonomously evolves strategies when win rate drops below 40%.

### Module Layout

```
config/          Settings (pydantic-settings, env vars with CTE_ prefix) + immutable risk constants
core/            MainEngine orchestrator, EventBus (pub-sub), data models (Signal, Trade, Position)
strategy/        Abstract base class + auto-discovered v1-v5 strategies + numpy/pandas indicators
risk/            RiskManager gatekeeper: circuit breaker, correlation filter, position sizer, validators
execution/       CCXT async exchange adapter, trade executor, order/position tracker
data/            MarketDataFeed (OHLCV fetch + parquet cache), storage I/O, schemas, validation
backtest/        Walk-forward backtest engine + data loader
evolution/       Autonomous loop: Observer → Reviewer → Designer → Backtester → Promoter
analysis/        Performance metrics (Sharpe, Sortino, drawdown, etc.), postmortem, report gen
security/        SecretsManager (keyring → .env → env fallback), API key leak audit scanner
monitor/         Textual TUI dashboard (live engine status, positions, trade history, event log)
```

### MainEngine Flow (core/engine.py)

1. **Startup**: Connect to exchange via CCXT, fetch balance, auto-discover strategies, sync open positions
2. **Scan cycle** (every 5min): For each symbol — fetch OHLCV, run active strategy, generate Signal, validate through RiskManager, execute trade if approved
3. **Position management**: Each tick checks SL/TP/trailing stop for open positions
4. **Micro-review** (every 20min): Logs volatility regime check
5. **Daily summary** (midnight UTC): Generate performance report, run evolution cycle, reset daily PnL

### Evolution Loop (evolution/)

Triggers when win rate < 40% or 3+ consecutive stop-losses:
- **Observer** gathers trade history + metrics
- **Reviewer** decides: NO_CHANGE, PARAM_TUNE, or LOGIC_RECONSTRUCT
- **Designer** generates candidate strategy (parameter random walk or fresh defaults)
- **Backtester** compares candidate vs current on historical data
- **Promoter** writes winning candidate to disk as active strategy

### Key Design Rules

- **Immutable risk constants** in `config/risk_constants.py` — no code can override them (2% max risk/trade, 6% daily loss limit, min 1.5 RR, etc.)
- **Strategy auto-discovery**: Adding `vN_*.py` in `strategy/` automatically registers it
- **Active strategy** written to `strategy/active_strategy.py` (auto-generated, do not edit manually)
- **Exchange-agnostic** via CCXT — just change `exchange_id` in settings
- **File-based persistence**: parquet (historical OHLCV), CSV (trade history), JSON (engine state, daily PnL)
- **Event-driven**: EventBus in `core/events.py` with SignalEvent, TradeEvent, RiskEvent, PositionClosedEvent
- All strategies extend `StrategyBase` (strategy/base.py) and must implement: `generate_signal()`, `required_lookback()`, `describe()`, `get_params()`, `set_params()`, `param_bounds`

### Settings

Environment variables with `CTE_` prefix (e.g., `CTE_SYMBOLS='["BTC/USDT:USDT","ETH/USDT:USDT"]'`) or `.env` file. Full schema in `config/settings.py`. Exchange credentials go through the system keyring via `keyring set crypto-engine <key>`.

## Available Strategies

| File | Version | Type | Best For |
|------|---------|------|----------|
| `strategy/v6_delphi_aggressive.py` | v6 | Delphi II Aggressive (multi-TF trend) | Trending markets, 1h |
| `strategy/v7_trend_pullback.py` | v7 | Trend Pullback (5m, high-freq) | BTC trending, 5m |
| `strategy/v8_mtf_trend.py` | v8 | MTF Trend (15m, medium-freq) | \
  Trend Pullback mode: BTC, SOL \
  RSI Reversion mode: ETH |

### v8 MTF Trend Usage

The v8 strategy has two modes:
- **mode=0 (Trend Pullback)**: EMA50 slope + ADX filter + pullback entry. Works on BTC, SOL at 15m.
- **mode=1 (RSI Reversion)**: RSI(14) extremes + EMA100 filter. Works on ETH at 30m.

Default risk is 2%/trade (from `PER_TRADE_MAX_RISK_PCT` in risk_constants). For smooth equity curves, limit to 0.5-1% per trade.

## Critical Bug Fixes

### BacktestEngine equity calculation (2026-05-15)

**Bug**: `equity *= (1 + pnl/100)` used asset return % instead of equity return %, ignoring position sizing leverage. High-frequency strategies appeared unprofitable because commission dominated the suppressed price moves.

**Fix**: Changed to `equity += pnl_dollars` using `(exit - entry) * pos_size`. This correctly accounts for leveraged position sizes.

**Impact**: All backtest results before this fix are unreliable. Re-run any backtests after the fix.
