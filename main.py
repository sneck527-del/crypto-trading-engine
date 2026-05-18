"""Crypto Trading & Evolution Engine — Main CLI

Usage:
    python main.py trade       # Start live/paper trading
    python main.py monitor     # Open standalone monitoring window
    python main.py backtest    # Run backtest on historical data
    python main.py fetch       # Fetch historical data from OKX
    python main.py evolve      # Run evolution cycle manually
    python main.py report      # Generate performance report
"""

import asyncio
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import click
from rich.console import Console

sys.path.insert(0, str(Path(__file__).parent))

from config.settings import TradingSettings

console = Console()


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


@click.group()
@click.option("--log-level", default="INFO", help="Logging level")
def cli(log_level: str):
    setup_logging(log_level)


def _write_pid():
    pid_path = Path("data_files/engine.pid")
    pid_path.write_text(str(os.getpid()))
    pid_path.with_suffix(".json").write_text(
        '{"started_at":"' + datetime.now(timezone.utc).isoformat() + '","status":"running"}'
    )

def _clean_pid():
    Path("data_files/engine.pid").unlink(missing_ok=True)
    Path("data_files/engine.json").unlink(missing_ok=True)


@cli.command()
@click.option("--sandbox/--live", default=True, help="Use sandbox/demo mode")
@click.option("--no-tui", is_flag=True, default=False, help="Disable TUI dashboard")
def trade(sandbox: bool, no_tui: bool):
    """Start the trading engine."""
    from core.engine import MainEngine
    from security.secrets import SecretsManager

    settings = TradingSettings()
    settings.exchange_sandbox = sandbox
    settings.tui_enabled = not no_tui

    console.print("[bold green]Starting Crypto Trading Engine[/bold green]")
    console.print(f"Exchange: {settings.exchange_id} (sandbox={sandbox})")
    console.print(f"Symbols: {settings.symbols}")
    console.print(f"Timeframe: {settings.timeframe}")
    console.print(f"Scan interval: {settings.scan_interval_seconds}s")
    console.print(f"Micro-review: {settings.micro_review_interval_seconds}s")
    console.print()

    try:
        api_key = SecretsManager.get(f"{settings.exchange_id}_api_key")
        api_secret = SecretsManager.get(f"{settings.exchange_id}_api_secret")
        passphrase = SecretsManager.get(f"{settings.exchange_id}_passphrase")
    except Exception as e:
        console.print(f"[red]ERROR: {e}[/red]")
        console.print("Set credentials first:")
        console.print("  keyring set crypto-engine okx_api_key YOUR_KEY")
        console.print("  keyring set crypto-engine okx_api_secret YOUR_SECRET")
        console.print("  keyring set crypto-engine okx_passphrase YOUR_PASSPHRASE")
        return

    _write_pid()

    engine = MainEngine(settings)

    async def run():
        await engine.startup(api_key, api_secret, passphrase)

        if settings.tui_enabled:
            from monitor.app import TradingDashboardApp
            app = TradingDashboardApp(engine)
            await app.run_async()
        else:
            await engine.run()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down...[/yellow]")
    finally:
        _clean_pid()


@cli.command()
def monitor():
    """Open standalone monitoring window."""
    from monitor.standalone import StandaloneMonitor
    app = StandaloneMonitor()
    app.run()


@cli.command()
@click.option("--symbol", default=None, help="Single symbol to backtest")
@click.option("--equity", default=10000.0, help="Initial equity")
def backtest(symbol, equity):
    """Run backtest on historical data."""
    from run_backtest import main as run_bt
    sys.argv = ["run_backtest", "--equity", str(equity)]
    if symbol:
        sys.argv.extend(["--symbol", symbol])
    run_bt()


@cli.command()
def fetch():
    """Fetch historical data from OKX."""
    from fetch_data import main as run_fetch
    asyncio.run(run_fetch())


@cli.command()
def evolve():
    """Run evolution cycle manually."""
    from evolution.evolution_logger import EvolutionLogger
    logger = EvolutionLogger()
    last = logger.read_last_entry()
    console.print("[bold]Last evolution entry:[/bold]")
    console.print(last)


@cli.command()
def report():
    """Generate performance report."""
    from data.storage import read_csv, read_json
    from pathlib import Path

    trades = read_csv(Path("data_files/trade_history.csv"))
    perf = read_json(Path("data_files/performance_report.json"))

    if perf:
        console.print("[bold]Performance Report[/bold]")
        metrics = perf.get("metrics", {})
        for k, v in metrics.items():
            if isinstance(v, float):
                console.print(f"  {k}: {v:.2f}")
            else:
                console.print(f"  {k}: {v}")
    else:
        console.print("[yellow]No performance report found. Run backtest first.[/yellow]")

    if not trades.empty:
        console.print(f"\n[bold]Trade History:[/bold] {len(trades)} trades recorded")
    else:
        console.print("[yellow]No trade history found.[/yellow]")


if __name__ == "__main__":
    cli()
