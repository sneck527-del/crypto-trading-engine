from __future__ import annotations

from textual.widgets import Static, DataTable, RichLog
from textual.containers import Horizontal
from rich.text import Text
from rich.columns import Columns


class BalanceBar(Static):
    def update_display(self, data: dict) -> None:
        total = data.get("total", 0)
        free = data.get("free", 0)
        used = data.get("used", 0)
        pnl = data.get("daily_pnl", 0)
        pnl_pct = data.get("daily_pnl_pct", 0)
        pos = data.get("open_positions", 0)
        max_pos = data.get("max_positions", 3)

        pnl_color = "green" if pnl >= 0 else "red"
        pnl_sign = "+" if pnl >= 0 else ""

        segments = [
            Text(f"  USDT Total: ${total:,.2f}", style="bold white"),
            Text(f"  Free: ${free:,.2f}", style="cyan"),
            Text(f"  Used: ${used:,.2f}", style="yellow"),
            Text(f"  Daily P&L: {pnl_sign}${pnl:,.2f} ({pnl_sign}{pnl_pct:.2f}%)", style=pnl_color),
            Text(f"  Positions: {pos}/{max_pos}", style="bold magenta"),
        ]
        self.update(Columns(segments, padding=2))


class PositionsTable(DataTable):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initialized = False

    def on_mount(self) -> None:
        self.add_columns("Symbol", "Side", "Entry", "Current", "Size", "SL", "TP", "Trail", "uPnL")
        self._initialized = True

    def update_positions(self, rows: list[dict]) -> None:
        if not self._initialized:
            return
        self.clear()
        if not rows:
            self.add_row("--", "--", "--", "--", "--", "--", "--", "--", "--")
            return
        for r in rows:
            pnl = r.get("unrealized_pnl", 0)
            pnl_style = "[green]" if pnl >= 0 else "[red]"
            side_style = "[cyan]LONG" if r["side"] == "long" else "[red]SHORT"
            trail = r.get("trailing_stop", "")
            trail_str = f"{trail:,.2f}" if trail else "--"
            self.add_row(
                r["symbol"],
                side_style,
                f"{r['entry_price']:,.2f}",
                f"{r.get('current_price', 0):,.2f}",
                f"{r['size']:.6f}",
                f"{r['stop_loss']:,.2f}",
                f"{r['take_profit']:,.2f}",
                trail_str,
                f"{pnl_style}{pnl:+,.2f}[/]",
            )


class TradeHistoryTable(DataTable):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initialized = False

    def on_mount(self) -> None:
        self.add_columns("Time", "Symbol", "Side", "Entry", "Size", "Status")
        self._initialized = True

    def update_trades(self, records: list[dict]) -> None:
        if not self._initialized:
            return
        self.clear()
        if not records:
            self.add_row("--", "--", "--", "--", "--", "--")
            return
        for r in records:
            ts = str(r.get("timestamp", ""))[:19]
            side = r.get("side", "")
            side_str = "[cyan]LONG" if side == "long" else "[red]SHORT" if side == "short" else side
            status = r.get("status", "")
            status_str = "[green]OPEN" if status == "open" else "[yellow]CLOSED" if status == "closed" else "[red]REJECTED" if status == "rejected" else status
            self.add_row(
                ts,
                str(r.get("symbol", "")),
                side_str,
                f"{r.get('entry_price', 0):,.2f}",
                f"{r.get('position_size', 0):.6f}",
                status_str,
            )


class EventLog(RichLog):
    def __init__(self, *args, **kwargs):
        super().__init__(max_lines=200, markup=True, *args, **kwargs)


class RunningIndicator(Static):
    """Big prominent indicator — shown at the top of the dashboard."""

    def update_status(self, is_running: bool) -> None:
        if is_running:
            self.styles.background = "green"
            self.update("[bold white]  BOT STATUS: RUNNING [/bold white]")
        else:
            self.styles.background = "red"
            self.update("[bold white]  BOT STATUS: STOPPED [/bold white]")


class EngineStatusBar(Static):
    def update_status(self, data: dict) -> None:
        version = data.get("strategy_version", "?")
        remaining = data.get("scan_remaining_seconds", 0)
        is_running = data.get("is_running", False)
        is_sandbox = data.get("is_sandbox", True)

        if is_running and remaining > 0:
            mins, secs = divmod(remaining, 60)
            countdown = f"{mins}m {secs:02d}s"
        elif is_running:
            countdown = "Scanning..."
        else:
            countdown = "Stopped"

        mode = "[yellow]SANDBOX[/]" if is_sandbox else "[bold red]LIVE[/]"
        status = "[green]Running[/]" if is_running else "[red]Stopped[/]"

        segments = [
            Text(f"  Strategy: {version}", style="bold cyan"),
            Text(f"  Next scan: {countdown}", style="white"),
            Text(f"  Mode: ", style="white"),
            Text(mode, style="bold"),
            Text(f"  {status}", style="bold green" if is_running else "bold red"),
        ]
        self.update(Columns(segments, padding=2))
