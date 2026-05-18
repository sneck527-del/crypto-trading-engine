import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from config.settings import TradingSettings
from config.risk_constants import TRAILING_START_PCT, TRAILING_DRAWDOWN_PCT, SL_MIN_PCT, TP_MIN_PCT
from core.events import EventBus, SignalEvent, TradeEvent, RiskEvent, PositionClosedEvent
from core.models import Signal, Trade, TradeStatus, TradeSide, RejectionReason, Position
from data.market_data import MarketDataFeed
from data.storage import append_csv, atomic_write_json, read_json
from execution.executor import TradeExecutor
from execution.exchange_adapter import ExchangeAdapter
from execution.order_manager import OrderManager
from risk.manager import RiskManager
from risk.position_sizer import floor_stop_loss, floor_take_profit
from strategy.registry import StrategyRegistry
from evolution.evolution_logger import EvolutionLogger
from evolution.observer import Observer
from evolution.reviewer import Reviewer, ReviewAction
from evolution.designer import Designer
from evolution.backtester import EvolutionBacktester
from evolution.promoter import Promoter
from analysis.performance import compute_metrics, should_trigger_evolution
from analysis.report_generator import generate_performance_report

logger = logging.getLogger(__name__)


class MainEngine:
    def __init__(self, settings: TradingSettings | None = None):
        self._settings = settings or TradingSettings()
        self._event_bus = EventBus()
        self._adapter: Optional[ExchangeAdapter] = None
        self._feed: Optional[MarketDataFeed] = None
        self._risk = RiskManager(max_concurrent_positions=self._settings.max_concurrent_positions)
        self._order_mgr = OrderManager()
        self._executor: Optional[TradeExecutor] = None
        self._registry = StrategyRegistry()
        self._evolution_logger = EvolutionLogger()
        self._observer = Observer()
        self._running = False
        self._equity: float = 0.0
        self._trades: list[Trade] = []
        self._last_micro_review: Optional[datetime] = None
        self._last_daily_summary: Optional[datetime] = None
        self._last_scan_time: Optional[datetime] = None

    @property
    def event_bus(self) -> EventBus:
        return self._event_bus

    @property
    def settings(self) -> TradingSettings:
        return self._settings

    @property
    def equity(self) -> float:
        return self._equity

    @property
    def adapter(self) -> Optional[ExchangeAdapter]:
        return self._adapter

    @property
    def order_manager(self) -> OrderManager:
        return self._order_mgr

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_strategy_version(self) -> str:
        return self._registry._active_version

    @property
    def daily_pnl(self) -> float:
        return self._risk._circuit_breaker._daily_pnl

    @property
    def daily_pnl_pct(self) -> float:
        return self._risk._circuit_breaker.get_daily_pnl_pct()

    @property
    def last_scan_time(self) -> Optional[datetime]:
        return self._last_scan_time

    async def fetch_current_balance(self) -> dict:
        if self._adapter:
            return await self._adapter.fetch_balance()
        return {}

    async def startup(self, api_key: str, api_secret: str, passphrase: str = "") -> None:
        self._adapter = ExchangeAdapter(self._settings)
        await self._adapter.connect(api_key, api_secret, passphrase)
        self._feed = MarketDataFeed(self._adapter.exchange, self._settings)
        self._executor = TradeExecutor(self._adapter, self._risk, self._order_mgr)

        balance = await self._feed.fetch_balance()
        usdt = balance.get("USDT", balance.get("total", {}))
        if isinstance(usdt, dict):
            self._equity = float(usdt.get("free", usdt.get("total", 10000)))
        else:
            self._equity = float(usdt) if usdt else 10000.0

        self._risk.initialize_daily(self._equity)
        self._risk.load_state()
        self._registry.auto_discover()

        for symbol in self._settings.symbols:
            await self._adapter.set_leverage(self._settings.leverage, symbol)

        self._load_state()
        await self._sync_exchange_positions()

        logger.info(f"Engine started. Equity: ${self._equity:.2f}. Strategy: {self._registry._active_version}")
        self._evolution_logger.log(f"Engine started. Equity=${self._equity:.2f}", "Startup")

    async def run(self) -> None:
        self._running = True
        logger.info("Main trading loop started")
        self._evolution_logger.log("Trading loop started", "Runtime")

        while self._running:
            try:
                await self._scan_cycle()
                await self._check_timers()
                for _ in range(self._settings.scan_interval_seconds):
                    if not self._running:
                        break
                    await asyncio.sleep(1)
            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}", exc_info=True)
                await asyncio.sleep(30)

        await self.shutdown()

    async def _sync_exchange_positions(self) -> None:
        if not self._adapter:
            return
        try:
            exchange_positions = await self._adapter.fetch_positions(self._settings.symbols)
            if not exchange_positions:
                return
            for ep in exchange_positions:
                symbol = ep.get("symbol", "")
                contracts_raw = ep.get("contracts", ep.get("contractSize"))
                if not contracts_raw:
                    continue
                contracts = float(contracts_raw)
                side_str = ep.get("side", "")
                entry_price_raw = ep.get("entryPrice", 0)
                entry_price = float(entry_price_raw) if entry_price_raw else 0.0
                unrealized_pnl_raw = ep.get("unrealizedPnl", 0)
                unrealized_pnl = float(unrealized_pnl_raw) if unrealized_pnl_raw else 0.0
                if contracts <= 0 or not symbol:
                    continue
                if self._order_mgr.get_position(symbol) is not None:
                    continue
                side = TradeSide.LONG if side_str in ("long", "buy") else TradeSide.SHORT
                position = Position(
                    symbol=symbol,
                    side=side,
                    entry_price=entry_price,
                    position_size=contracts,
                    stop_loss=0.0,
                    take_profit=0.0,
                    entry_time=datetime.now(timezone.utc),
                    unrealized_pnl=unrealized_pnl,
                )
                self._order_mgr.add_position(position)
                self._risk.register_open_position(symbol)
                logger.info(f"Synced exchange position: {symbol} {side.value} size={contracts}")
        except Exception as e:
            logger.warning(f"Failed to sync exchange positions: {e}")

    async def _scan_cycle(self) -> None:
        self._last_scan_time = datetime.now(timezone.utc)
        strategy_cls = self._registry.get_active()
        strategy = strategy_cls()

        for symbol in self._settings.symbols:
            try:
                position = self._order_mgr.get_position(symbol)
                if position is not None:
                    await self._manage_position(symbol, position)
                    continue

                df = await self._feed.fetch_latest(symbol)
                if df.empty:
                    continue

                signal = strategy.generate_signal(df, self._equity, symbol)
                if signal is None:
                    continue

                logger.info(f"Signal generated: {symbol} {signal.side.value} @ {signal.entry_price:.2f}")
                await self._event_bus.publish(SignalEvent(signal))
                trade = await self._executor.process_signal(signal, self._equity)

                if trade.status == TradeStatus.REJECTED:
                    logger.warning(f"Trade rejected: {trade.rejection_reason}")
                    await self._event_bus.publish(RiskEvent(signal, False, trade.rejection_reason))
                else:
                    self._trades.append(trade)
                    self._record_trade(trade)
                    await self._event_bus.publish(TradeEvent(trade))

            except Exception as e:
                logger.error(f"Error scanning {symbol}: {e}")

    async def _manage_position(self, symbol: str, position: Position) -> None:
        try:
            ticker = await self._adapter.fetch_ticker(symbol) if self._adapter else None
            if not ticker or "last" not in ticker:
                return
            current_price = float(ticker["last"])

            should_close = False
            close_reason = ""

            if position.side == TradeSide.LONG:
                if current_price <= position.stop_loss:
                    should_close = True
                    close_reason = "stop_loss"
                elif current_price >= position.take_profit:
                    should_close = True
                    close_reason = "take_profit"
                else:
                    profit_pct = (current_price - position.entry_price) / position.entry_price * 100
                    act_pct = position.trailing_activation_pct if position.trailing_activation_pct is not None else TRAILING_START_PCT
                    dist_pct = position.trailing_distance_pct if position.trailing_distance_pct is not None else TRAILING_DRAWDOWN_PCT
                    if profit_pct >= act_pct:
                        if position.peak_price is None or current_price > position.peak_price:
                            position.peak_price = current_price
                        if position.peak_price:
                            trail_price = position.peak_price * (1 - dist_pct / 100)
                            if position.trailing_stop_price is None or trail_price > position.trailing_stop_price:
                                position.trailing_stop_price = trail_price
                        if position.trailing_stop_price and current_price <= position.trailing_stop_price:
                            should_close = True
                            close_reason = "trailing_stop"
            else:
                if current_price >= position.stop_loss:
                    should_close = True
                    close_reason = "stop_loss"
                elif current_price <= position.take_profit:
                    should_close = True
                    close_reason = "take_profit"
                else:
                    profit_pct = (position.entry_price - current_price) / position.entry_price * 100
                    act_pct = position.trailing_activation_pct if position.trailing_activation_pct is not None else TRAILING_START_PCT
                    dist_pct = position.trailing_distance_pct if position.trailing_distance_pct is not None else TRAILING_DRAWDOWN_PCT
                    if profit_pct >= act_pct:
                        if position.peak_price is None or current_price < position.peak_price:
                            position.peak_price = current_price
                        if position.peak_price:
                            trail_price = position.peak_price * (1 + dist_pct / 100)
                            if position.trailing_stop_price is None or trail_price < position.trailing_stop_price:
                                position.trailing_stop_price = trail_price
                        if position.trailing_stop_price and current_price >= position.trailing_stop_price:
                            should_close = True
                            close_reason = "trailing_stop"

            if should_close:
                await self._close_position(symbol, position, current_price, close_reason)

        except Exception as e:
            logger.error(f"Error managing position for {symbol}: {e}")

    async def _close_position(self, symbol: str, position: Position,
                               exit_price: float, reason: str) -> None:
        side = "sell" if position.side == TradeSide.LONG else "buy"
        pos_side = "long" if position.side == TradeSide.LONG else "short"
        try:
            if self._adapter:
                await self._adapter.create_market_order(
                    symbol=symbol, side=side, amount=position.position_size,
                    pos_side=pos_side, reduce_only=True,
                )
        except Exception as e:
            logger.error(f"Failed to close position {symbol}: {e}")
            return

        if position.side == TradeSide.LONG:
            realized_pnl = (exit_price - position.entry_price) * position.position_size
        else:
            realized_pnl = (position.entry_price - exit_price) * position.position_size
        realized_pnl_pct = (realized_pnl / (position.entry_price * position.position_size)) * 100 if position.position_size > 0 else 0

        self._equity += realized_pnl
        self._order_mgr.remove_position(symbol)
        self._risk.close_position(symbol, realized_pnl, self._equity)

        trade = Trade(
            trade_id=f"{symbol.replace('/', '').replace(':', '')}_CLOSE_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            signal=Signal(
                timestamp=datetime.now(timezone.utc),
                symbol=symbol,
                side=position.side,
                entry_price=position.entry_price,
                stop_loss=position.stop_loss,
                take_profit=position.take_profit,
                strategy_name="close",
                strategy_version="manual",
            ),
            position_size=position.position_size,
            status=TradeStatus.CLOSED,
            entry_time=position.entry_time,
            exit_time=datetime.now(timezone.utc),
            exit_price=exit_price,
            realized_pnl=realized_pnl,
            realized_pnl_pct=realized_pnl_pct,
        )
        self._trades.append(trade)
        self._record_trade(trade)

        await self._event_bus.publish(PositionClosedEvent(
            symbol=symbol,
            exit_price=exit_price,
            realized_pnl=realized_pnl,
            realized_pnl_pct=realized_pnl_pct,
            exit_time=datetime.now(timezone.utc),
            trade=trade,
        ))
        logger.info(f"Position closed: {symbol} {reason} PnL=${realized_pnl:+,.2f}")

    async def _check_timers(self) -> None:
        now = datetime.now(timezone.utc)

        if self._last_micro_review is None or (now - self._last_micro_review).total_seconds() >= self._settings.micro_review_interval_seconds:
            await self._micro_review()
            self._last_micro_review = now

        if self._last_daily_summary is None or (now - self._last_daily_summary).days >= 1:
            if now.hour == self._settings.daily_summary_hour:
                await self._daily_summary()
                self._last_daily_summary = now

    async def _micro_review(self) -> None:
        for symbol in self._settings.symbols:
            try:
                df = await self._feed.fetch_latest(symbol)
                if df.empty:
                    continue

                if "atr" not in df.columns:
                    from strategy.indicators import add_atr
                    df = add_atr(df)

                current_atr = df["atr"].iloc[-1] if "atr" in df.columns and not df["atr"].empty else 0
                avg_atr = df["atr"].mean() if "atr" in df.columns and not df["atr"].empty else 0
                regime_match = avg_atr == 0 or abs(current_atr - avg_atr) / avg_atr < 0.5

                self._evolution_logger.log_micro_review(symbol, regime_match, f"ATR: {current_atr:.4f}, Avg: {avg_atr:.4f}")
            except Exception as e:
                logger.error(f"Micro-review error for {symbol}: {e}")

    async def _daily_summary(self) -> None:
        report = generate_performance_report(self._trades, self._equity)
        logger.info(f"Daily summary: win_rate={report['metrics']['win_rate']:.1f}%")

        if self._settings.evolution_enabled:
            await self._run_evolution_cycle()

        self._risk.reset_daily()
        self._save_state()
        self._evolution_logger.log(f"Daily summary complete. Equity: ${self._equity:.2f}", "Daily Summary")

    async def _run_evolution_cycle(self) -> None:
        observation = self._observer.observe(
            volatility={},
            metrics=generate_performance_report(self._trades, self._equity).get("metrics", {}),
        )
        reviewer = Reviewer()
        review = reviewer.review(observation)

        if review.action == ReviewAction.NO_CHANGE:
            self._evolution_logger.log(review.diagnosis, "Evolution")
            return

        current = self._registry.get_active()()
        designer = Designer()
        candidate = designer.design(review, current)

        if candidate is None:
            return

        from backtest.data_loader import load_historical_parquet
        from backtest.engine import BacktestEngine

        bt_engine = BacktestEngine()
        evo_bt = EvolutionBacktester(bt_engine)

        for symbol in self._settings.symbols:
            data = load_historical_parquet(symbol, self._settings.timeframe)
            if data is None:
                continue

            comparison = evo_bt.compare(candidate, current, data, symbol)

            if comparison.passed:
                promoter = Promoter(self._evolution_logger)
                promoter.promote(candidate, comparison, self._registry)
                self._evolution_logger.log(
                    f"Strategy evolved: {comparison.current_result.strategy_version} -> {comparison.candidate_result.strategy_version}",
                    "Evolution"
                )
                break
            else:
                self._evolution_logger.log_rejection(candidate, {"new_version": "candidate", "reason": comparison.reason})

    def _record_trade(self, trade: Trade) -> None:
        row = {
            "trade_id": trade.trade_id,
            "timestamp": trade.entry_time.isoformat() if trade.entry_time else "",
            "symbol": trade.signal.symbol,
            "side": trade.signal.side.value,
            "entry_price": trade.signal.entry_price,
            "stop_loss": trade.signal.stop_loss,
            "take_profit": trade.signal.take_profit,
            "position_size": trade.position_size,
            "status": trade.status.value,
            "strategy_name": trade.signal.strategy_name,
            "strategy_version": trade.signal.strategy_version,
        }
        append_csv(Path("data_files/trade_history.csv"), row)

    def _save_state(self) -> None:
        state = {
            "active_strategy_version": self._registry._active_version,
            "equity": self._equity,
            "daily_pnl": self._risk._circuit_breaker._daily_pnl,
            "last_scan_time": datetime.now(timezone.utc).isoformat(),
            "trades_count": len(self._trades),
        }
        atomic_write_json(Path("data_files/state.json"), state)
        self._risk.save_state()

    def _load_state(self) -> None:
        state = read_json(Path("data_files/state.json"))
        if state:
            version = state.get("active_strategy_version", "v9")
            try:
                self._registry.set_active(version)
            except ValueError:
                pass

    async def shutdown(self) -> None:
        self._running = False
        self._save_state()
        if self._adapter:
            await self._adapter.close()
        logger.info("Engine shutdown complete")

    def stop(self) -> None:
        self._running = False
