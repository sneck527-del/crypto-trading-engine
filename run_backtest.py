"""Run backtest on historical data for all configured symbols.

Usage:
    python run_backtest.py
    python run_backtest.py --symbol BTC/USDT:USDT
    python run_backtest.py --equity 50000
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rich.console import Console
from rich.table import Table

from backtest.engine import BacktestEngine
from backtest.data_loader import load_historical_parquet, list_available_data
from config.settings import TradingSettings
from strategy.v1_volatility_breakout import VolatilityBreakoutV1


def main():
    parser = argparse.ArgumentParser(description="Run backtest on historical data")
    parser.add_argument("--symbol", type=str, default=None, help="Single symbol to test")
    parser.add_argument("--equity", type=float, default=10000.0, help="Initial equity")
    parser.add_argument("--commission", type=float, default=0.0006, help="Commission rate")
    args = parser.parse_args()

    console = Console()
    settings = TradingSettings()
    symbols = [args.symbol] if args.symbol else settings.symbols

    strategy = VolatilityBreakoutV1()
    console.print(f"\n[bold]Strategy: {strategy.name} {strategy.version}[/bold]")
    console.print(f"Description: {strategy.describe()}")
    console.print(f"Parameters: {json.dumps(strategy.get_params(), indent=2)}")
    console.print()

    available = list_available_data()
    console.print(f"Available data files: {len(available)}")
    for f in available:
        console.print(f"  {f.name}")
    console.print()

    engine = BacktestEngine(commission=args.commission, initial_equity=args.equity)

    all_results = []
    for symbol in symbols:
        console.print(f"[bold cyan]Backtesting {symbol}...[/bold cyan]")
        df = load_historical_parquet(symbol, settings.timeframe)
        if df is None:
            console.print(f"  [red]No data found for {symbol}[/red]")
            continue

        console.print(f"  Data: {len(df)} candles, {df.index[0]} -> {df.index[-1]}")

        strategy_fresh = VolatilityBreakoutV1()
        result = engine.run(strategy_fresh, df, symbol)
        all_results.append(result)

        table = Table(title=f"{symbol} Backtest Results")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        table.add_row("Total Trades", str(result.total_trades))
        table.add_row("Winning Trades", str(result.winning_trades))
        table.add_row("Losing Trades", str(result.losing_trades))
        table.add_row("Win Rate", f"{result.win_rate:.1f}%")
        table.add_row("Avg Win", f"{result.avg_win_pct:.2f}%")
        table.add_row("Avg Loss", f"{result.avg_loss_pct:.2f}%")
        table.add_row("Profit Factor", f"{result.profit_factor:.2f}")
        table.add_row("Max Drawdown", f"{result.max_drawdown_pct:.2f}%")
        table.add_row("Sharpe Ratio", f"{result.sharpe_ratio:.2f}")
        table.add_row("Total Return", f"{result.total_return_pct:.2f}%")
        table.add_row("Final Equity", f"${result.final_equity:.2f}")
        console.print(table)
        console.print()

    if all_results:
        report = {
            "strategy": strategy.name,
            "version": strategy.version,
            "parameters": strategy.get_params(),
            "initial_equity": args.equity,
            "commission": args.commission,
            "results": [
                {
                    "symbol": r.symbol,
                    "total_trades": r.total_trades,
                    "win_rate": r.win_rate,
                    "profit_factor": r.profit_factor,
                    "max_drawdown_pct": r.max_drawdown_pct,
                    "sharpe_ratio": r.sharpe_ratio,
                    "total_return_pct": r.total_return_pct,
                    "final_equity": r.final_equity,
                }
                for r in all_results
            ],
        }
        report_path = Path("data_files") / "performance_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w") as f:
            json.dump(report, f, indent=2, default=str)
        console.print(f"[green]Report saved to {report_path}[/green]")


if __name__ == "__main__":
    main()
