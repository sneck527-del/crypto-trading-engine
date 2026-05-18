"""Standalone TUI monitor — reads exchange + state files, no engine needed."""
from __future__ import annotations

import csv
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.reactive import reactive
from textual.widgets import Header, Footer, Static, DataTable, RichLog

logger = logging.getLogger(__name__)

# ── CJK-aware padding (Chinese chars are 2 terminal cols wide) ──
try:
    from wcwidth import wcswidth as _wcw
except ImportError:
    def _wcw(s: str) -> int: return len(s)


def pad_cjk(text: str, width: int) -> str:
    """Pad to *visual* column width, accounting for full-width CJK chars."""
    text = str(text)
    # strip Rich markup for width measurement
    import re
    plain = re.sub(r"\[/?\w+(?:=.*?)?\]", "", text)
    vis = _wcw(plain)
    return text + " " * max(0, width - vis)


PID_PATH = Path("data_files/engine.pid")
STATE_PATH = Path("data_files/state.json")
ENGINE_META_PATH = Path("data_files/engine.json")
TRADE_HISTORY_PATH = Path("data_files/trade_history.csv")
DAILY_PNL_PATH = Path("data_files/daily_pnl.json")

if sys.platform == "win32":

    def _process_exists(pid: int) -> bool:
        try:
            result = subprocess.run(
                ["tasklist.exe", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, text=True, timeout=5,
            )
            return str(pid) in result.stdout
        except Exception:
            return False
else:
    def _process_exists(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _check_engine_alive() -> tuple[bool, Optional[int]]:
    try:
        if not PID_PATH.exists():
            return False, None
        pid = int(PID_PATH.read_text().strip())
        return _process_exists(pid), pid
    except (OSError, ValueError):
        return False, None


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _read_trade_history(limit: int = 20) -> list[dict]:
    try:
        with open(TRADE_HISTORY_PATH, newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        return rows[-limit:]
    except (FileNotFoundError, OSError):
        return []


class StatusBar(Static):
    """顶部状态栏：引擎状态 + 余额 + 每日统计."""
    alive = reactive(False)
    equity = reactive(0.0)
    strategy = reactive("--")
    pnl = reactive(0.0)
    daily_pnl = reactive(0.0)
    daily_trades = reactive(0)
    daily_limit_pct = reactive(0.0)

    def _render_status(self) -> None:
        status = "[bold green]● 运行中[/]" if self.alive else "[bold red]● 已停止[/]"
        pnl_str = f"[green]+${self.pnl:+,.2f}[/]" if self.pnl >= 0 else f"[red]-${self.pnl:+,.2f}[/]"
        dpnl_str = f"[green]+${self.daily_pnl:+,.2f}[/]" if self.daily_pnl >= 0 else f"[red]-${self.daily_pnl:+,.2f}[/]"
        limit_bar = self._limit_bar(self.daily_limit_pct)
        self.update(
            f"  {status}  |  余额: [bold white]${self.equity:,.2f}[/]  |  "
            f"累计盈亏: {pnl_str}  |  策略: [bold]{self.strategy}[/]  |  "
            f"[bold]今日[/] 盈亏: {dpnl_str}  笔数: {self.daily_trades}  {limit_bar}"
        )

    def watch_alive(self, alive: bool) -> None: self._render_status()
    def watch_equity(self, equity: float) -> None: self._render_status()
    def watch_strategy(self, strategy: str) -> None: self._render_status()
    def watch_pnl(self, pnl: float) -> None: self._render_status()
    def watch_daily_pnl(self, daily_pnl: float) -> None: self._render_status()
    def watch_daily_trades(self, daily_trades: int) -> None: self._render_status()
    def watch_daily_limit_pct(self, daily_limit_pct: float) -> None: self._render_status()

    @staticmethod
    def _limit_bar(pct: float) -> str:
        """显示每日亏损限额进度条."""
        max_loss = 6.0
        used = min(abs(pct) / max_loss, 1.0) if pct < 0 else 0.0
        bar_len = 10
        filled = int(used * bar_len)
        bar = "█" * filled + "░" * (bar_len - filled)
        if used >= 0.8:
            color = "red"
        elif used >= 0.5:
            color = "yellow"
        else:
            color = "green"
        return f"亏损限额: [{color}]{bar}[/] {pct:.1f}%/{max_loss:.0f}%"


class PositionsTable(Static):
    """当前持仓列表。"""

    W = {"sym": 18, "side": 6, "size": 10, "entry": 14, "mark": 14, "pnl": 14, "pct": 8}

    def on_mount(self) -> None:
        self._positions: list[dict] = []

    def refresh_positions(self, positions: list[dict]) -> None:
        self._positions = positions
        if not positions:
            self.update("[dim]暂无持仓[/dim]")
            return
        w = self.W
        hdr = (
            f"{pad_cjk('币种', w['sym'])} "
            f"{pad_cjk('方向', w['side'])} "
            f"{pad_cjk('数量', w['size'])} "
            f"{pad_cjk('开仓价', w['entry'])} "
            f"{pad_cjk('标记价', w['mark'])} "
            f"{pad_cjk('盈亏', w['pnl'])} "
            f"{pad_cjk('盈亏%', w['pct'])}"
        )
        sep = "─" * (sum(w.values()) + len(w))
        lines = [hdr, sep]
        for p in positions:
            side = "多" if p.get("side") == "long" else "空"
            pnl = float(p.get("unrealizedPnl", 0))
            pnl_pct = float(p.get("unrealizedPnlPct", 0))
            pnl_s = f"[green]{pnl:+,.2f}[/]" if pnl >= 0 else f"[red]{pnl:+,.2f}[/]"
            mark = p.get("markPrice", p.get("lastPrice", ""))
            sym_s = p.get("symbol", "")
            size_s = f"{float(p.get('contracts',0)):.4f}"
            entry_s = f"{float(p.get('entryPrice',0)):.2f}"
            mark_s = f"{float(mark):.2f}" if mark else "0.00"
            pct_s = f"{pnl_pct:+.2f}%"
            lines.append(
                f"{pad_cjk(sym_s, w['sym'])} "
                f"{pad_cjk(side, w['side'])} "
                f"{pad_cjk(size_s, w['size'])} "
                f"{pad_cjk(entry_s, w['entry'])} "
                f"{pad_cjk(mark_s, w['mark'])} "
                f"{pad_cjk(pnl_s, w['pnl'])} "
                f"{pad_cjk(pct_s, w['pct'])}"
            )
        self.update("\n".join(lines))


class TradeHistoryTable(Static):
    W = {"time": 20, "sym": 18, "side": 8, "pnl": 14, "reason": 14}

    def refresh_trades(self, trades: list[dict]) -> None:
        if not trades:
            self.update("[dim]暂无交易记录[/dim]")
            return
        w = self.W
        hdr = (
            f"{pad_cjk('时间', w['time'])} "
            f"{pad_cjk('币种', w['sym'])} "
            f"{pad_cjk('方向', w['side'])} "
            f"{pad_cjk('盈亏', w['pnl'])} "
            f"{pad_cjk('原因', w['reason'])}"
        )
        sep = "─" * (sum(w.values()) + len(w))
        lines = [hdr, sep]
        for t in reversed(trades):
            pnl_str = t.get("realized_pnl", "0")
            try:
                pnl_f = float(pnl_str)
                pnl_s = f"[green]{pnl_f:+,.2f}[/]" if pnl_f >= 0 else f"[red]{pnl_f:+,.2f}[/]"
            except (ValueError, TypeError):
                pnl_s = pnl_str
            side = t.get("side", "?")
            side_cn = "卖出" if side == "sell" else "买入" if side == "buy" else side
            ts_s = t.get("timestamp", "?")[:19]
            sym_s = t.get("symbol", "?")
            reason_s = t.get("reason", "?")[:14]
            lines.append(
                f"{pad_cjk(ts_s, w['time'])} "
                f"{pad_cjk(sym_s, w['sym'])} "
                f"{pad_cjk(side_cn, w['side'])} "
                f"{pad_cjk(pnl_s, w['pnl'])} "
                f"{pad_cjk(reason_s, w['reason'])}"
            )
        self.update("\n".join(lines))


class EventLog(RichLog):
    """事件日志面板。"""
    def on_mount(self) -> None:
        self.write("[dim]监控已启动[/dim]")
        self.max_lines = 100


class StandaloneMonitor(App):
    CSS = """
    Screen { layout: vertical; }
    #status-bar { height: 3; padding: 0 1; border-bottom: solid $primary; }
    #positions-box { height: 1fr; min-height: 6; padding: 1 1; border: solid $primary; margin: 0 1; }
    #bottom-split { height: 2fr; layout: horizontal; }
    #trade-box { width: 1fr; padding: 1 1; border: solid $primary; margin: 0 0 0 1; }
    #event-box { width: 1fr; padding: 1 1; border: solid $primary; margin: 0 1 0 0; }
    #engine-info { height: 3; padding: 0 1; border-top: solid $primary; content-align: center middle; color: $text-muted; }
    """

    TITLE = "交易监控面板"
    SUB_TITLE = "读取交易所 + 状态文件"

    BINDINGS = [
        Binding("q", "quit", "退出"),
        Binding("r", "force_refresh", "刷新"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield StatusBar(id="status-bar")
        yield Static("[bold]当前持仓[/bold]", classes="section-title")
        yield PositionsTable(id="positions-box")
        with Horizontal(id="bottom-split"):
            yield Static("[bold]交易历史[/bold]", classes="section-title")
            yield TradeHistoryTable(id="trade-box")
            yield Static("[bold]事件日志[/bold]", classes="section-title")
            yield EventLog(id="event-box")
        yield Static(id="engine-info")
        yield Footer()

    def on_mount(self) -> None:
        self._exchange = None
        self._api_ok = False
        self.set_interval(3, self._refresh)
        self._refresh()

    async def _connect_exchange(self) -> bool:
        if self._exchange:
            return True
        try:
            from security.secrets import SecretsManager
            from execution.exchange_adapter import ExchangeAdapter
            from config.settings import TradingSettings

            s = TradingSettings()
            s.exchange_sandbox = True
            adapter = ExchangeAdapter(s)
            api_key = SecretsManager.get("okx_api_key")
            api_secret = SecretsManager.get("okx_api_secret")
            passphrase = SecretsManager.get("okx_passphrase")
            await adapter.connect(api_key, api_secret, passphrase)
            self._exchange = adapter
            self._api_ok = True
            self.query_one("#event-box", EventLog).write("[green]已连接交易所[/]")
            return True
        except Exception as e:
            if not self._api_ok:
                self.query_one("#event-box", EventLog).write(f"[yellow]交易所: {e}[/]")
                self._api_ok = True  # only log once
            return False

    async def _refresh(self) -> None:
        alive_pid, pid = _check_engine_alive()
        state = _read_json(STATE_PATH)
        meta = _read_json(ENGINE_META_PATH)
        daily = _read_json(DAILY_PNL_PATH)

        # Status bar
        sb = self.query_one("#status-bar", StatusBar)
        # 先设为本机引擎状态，后面连接成功后会覆盖
        sb.alive = alive_pid
        # 优先从 state.json 读余额，否则保持上次的值
        if state and state.get("equity", 0) > 0:
            sb.equity = state.get("equity", sb.equity)
        sb.strategy = state.get("active_strategy_version", meta.get("strategy", "--"))
        sb.pnl = state.get("daily_pnl", 0)
        # 每日统计
        sb.daily_pnl = daily.get("daily_pnl", 0)
        sb.daily_trades = daily.get("trade_count", 0)
        daily_start = daily.get("daily_start_equity")
        if daily_start:
            daily_pnl_pct = (daily.get("daily_pnl", 0) / daily_start) * 100
        else:
            daily_pnl_pct = 0
        sb.daily_limit_pct = daily_pnl_pct

        # Exchange data
        connected = await self._connect_exchange()
        if connected and self._exchange:
            # 能连上交易所就算"运行中"（不管引擎是否在本机）
            sb.alive = True
            try:
                from config.settings import TradingSettings
                syms = TradingSettings().symbols
                pos = await self._exchange.fetch_positions(syms)
                active = [p for p in pos if float(p.get("contracts", 0) or 0) > 0]
                self.query_one("#positions-box", PositionsTable).refresh_positions(active)
            except Exception as e:
                self.query_one("#event-box", EventLog).write(f"[red]获取持仓失败: {e}[/]")

            try:
                bal = await self._exchange.exchange.fetch_balance()
                # OKX USDT余额通常在 info 或 free/total 中
                usdt = bal.get("USDT", {})
                total = float(usdt.get("total", 0))
                if total > 0:
                    sb.equity = total
            except Exception as e:
                self.query_one("#event-box", EventLog).write(f"[yellow]获取余额失败: {e}[/]")

        # Trade history
        trades = _read_trade_history(20)
        self.query_one("#trade-box", TradeHistoryTable).refresh_trades(trades)

        # Engine info
        started = meta.get("started_at", "")[:19] if meta else ""
        last_scan = state.get("last_scan_time", "")[:19] if state else ""
        trade_count = state.get("trades_count", 0)
        self.query_one("#engine-info", Static).update(
            f"最后扫描: {last_scan or '--'}  |  "
            f"启动时间: {started or '--'}  |  "
            f"累计交易: {trade_count}  |  "
            f"PID: {pid or '--'}  |  "
            f"刷新: 每3秒"
        )

    async def action_force_refresh(self) -> None:
        await self._refresh()

    async def action_quit(self) -> None:
        if self._exchange:
            await self._exchange.close()
        self.exit()


if __name__ == "__main__":
    app = StandaloneMonitor()
    app.run()
