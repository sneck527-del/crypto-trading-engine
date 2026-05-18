from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import Header, Footer
from textual.containers import Horizontal

from core.events import SignalEvent, TradeEvent, RiskEvent, PositionClosedEvent
from core.models import TradeStatus
from monitor.data_provider import DashboardDataProvider
from monitor.widgets import BalanceBar, PositionsTable, TradeHistoryTable, EventLog, EngineStatusBar, RunningIndicator

if TYPE_CHECKING:
    from core.engine import MainEngine

logger = logging.getLogger(__name__)

CSS = """
Screen {
    layout: vertical;
}

#balance-bar {
    height: 3;
    padding: 0 1;
    border-bottom: solid $primary;
}

#running-indicator {
    height: 3;
    content-align: center middle;
    text-style: bold;
}

#positions-table {
    height: 1fr;
    min-height: 8;
}

#bottom-split {
    height: 2fr;
    layout: horizontal;
}

#trade-history {
    width: 1fr;
    min-width: 40;
    border-right: solid $primary;
}

#event-log {
    width: 1fr;
    min-width: 40;
}

#engine-status {
    height: 3;
    padding: 0 1;
    border-top: solid $primary;
}
"""


class TradingDashboardApp(App):
    CSS = CSS
    TITLE = "Crypto Trading Engine"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "force_refresh", "Force Refresh"),
    ]

    def __init__(self, engine: MainEngine):
        super().__init__()
        self._engine = engine
        self._provider = DashboardDataProvider(engine)

    def compose(self) -> ComposeResult:
        yield Header()
        yield RunningIndicator(id="running-indicator")
        yield BalanceBar(id="balance-bar")
        yield PositionsTable(id="positions-table")
        with Horizontal(id="bottom-split"):
            yield TradeHistoryTable(id="trade-history")
            yield EventLog(id="event-log")
        yield EngineStatusBar(id="engine-status")
        yield Footer()

    def on_mount(self) -> None:
        self._subscribe_events()
        self.run_worker(self._engine_loop, exclusive=True, name="engine")
        self.set_interval(5, self._refresh_data)
        self.set_interval(10, self._refresh_trades)
        self.set_interval(1, self._refresh_status)

    async def _engine_loop(self) -> None:
        try:
            await self._engine.run()
        except Exception as e:
            logger.error(f"Engine worker error: {e}")
            try:
                self.query_one("#event-log", EventLog).write(f"[red]ENGINE ERROR: {e}[/red]")
            except Exception:
                pass

    def _subscribe_events(self) -> None:
        bus = self._engine.event_bus
        bus.subscribe(SignalEvent, self._on_signal)
        bus.subscribe(TradeEvent, self._on_trade)
        bus.subscribe(RiskEvent, self._on_risk)
        bus.subscribe(PositionClosedEvent, self._on_position_closed)

    async def _on_signal(self, event: SignalEvent) -> None:
        s = event.signal
        self.query_one("#event-log", EventLog).write(
            f"[cyan][SIGNAL][/] {s.symbol} {s.side.value} @ {s.entry_price:.2f}"
        )

    async def _on_trade(self, event: TradeEvent) -> None:
        t = event.trade
        if t.status == TradeStatus.REJECTED:
            color = "red"
            label = "REJECTED"
        elif t.status == TradeStatus.OPEN:
            color = "green"
            label = "OPENED"
        else:
            color = "yellow"
            label = t.status.value.upper()
        self.query_one("#event-log", EventLog).write(
            f"[{color}][TRADE {label}][/] {t.signal.symbol} {t.signal.side.value} size={t.position_size:.6f}"
        )

    async def _on_risk(self, event: RiskEvent) -> None:
        reason = event.reason.value if event.reason else "unknown"
        self.query_one("#event-log", EventLog).write(
            f"[yellow][RISK][/] {event.signal.symbol} rejected: {reason}"
        )

    async def _on_position_closed(self, event: PositionClosedEvent) -> None:
        pnl_color = "green" if event.realized_pnl >= 0 else "red"
        self.query_one("#event-log", EventLog).write(
            f"[{pnl_color}][CLOSED][/] {event.symbol} PnL: ${event.realized_pnl:+,.2f} ({event.realized_pnl_pct:+.2f}%)"
        )

    async def _refresh_data(self) -> None:
        try:
            balance = await self._provider.get_balance_info()
            self.query_one("#balance-bar", BalanceBar).update_display(balance)

            positions = await self._provider.get_positions_data()
            self.query_one("#positions-table", PositionsTable).update_positions(positions)
        except Exception:
            pass

    async def _refresh_trades(self) -> None:
        try:
            trades = self._provider.get_trade_history(limit=20)
            self.query_one("#trade-history", TradeHistoryTable).update_trades(trades)
        except Exception:
            pass

    def _refresh_status(self) -> None:
        status = self._provider.get_engine_status()
        self.query_one("#running-indicator", RunningIndicator).update_status(status["is_running"])
        self.query_one("#engine-status", EngineStatusBar).update_status(status)

    async def action_force_refresh(self) -> None:
        await self._refresh_data()
        await self._refresh_trades()
        self._refresh_status()

    async def action_quit(self) -> None:
        self._engine.stop()
        await asyncio.sleep(2)
        await self._engine.shutdown()
        self.exit()
