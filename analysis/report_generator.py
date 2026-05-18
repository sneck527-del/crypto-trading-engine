import json
from datetime import datetime, timezone
from pathlib import Path

from analysis.performance import compute_metrics
from analysis.postmortem import batch_classify
from core.models import Trade, PerformanceMetrics, StopLossClassification


def generate_performance_report(trades: list[Trade], equity: float, output_path: str = "data_files/performance_report.json") -> dict:
    metrics = compute_metrics(trades, equity)
    sl_classification = batch_classify(trades)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "equity": equity,
        "metrics": {
            "total_trades": metrics.total_trades,
            "winning_trades": metrics.winning_trades,
            "losing_trades": metrics.losing_trades,
            "win_rate": metrics.win_rate,
            "avg_win_pct": metrics.avg_win,
            "avg_loss_pct": metrics.avg_loss,
            "profit_factor": metrics.profit_factor,
            "max_drawdown_pct": metrics.max_drawdown_pct,
            "sharpe_ratio": metrics.sharpe_ratio,
            "sortino_ratio": metrics.sortino_ratio,
        },
        "stop_loss_analysis": {
            "systematic_wear": len(sl_classification[StopLossClassification.SYSTEMATIC_WEAR]),
            "logical_failure": len(sl_classification[StopLossClassification.LOGICAL_FAILURE]),
        },
        "period_start": metrics.period_start.isoformat() if metrics.period_start else None,
        "period_end": metrics.period_end.isoformat() if metrics.period_end else None,
    }

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    return report


def generate_daily_summary(trades: list[Trade], equity: float, evolution_notes: str = "") -> str:
    metrics = compute_metrics(trades, equity)
    sl = batch_classify(trades)

    summary = f"""# Daily Summary — {datetime.now(timezone.utc).strftime('%Y-%m-%d')}

## Performance
- Equity: ${equity:.2f}
- Total Trades: {metrics.total_trades}
- Win Rate: {metrics.win_rate:.1f}%
- Profit Factor: {metrics.profit_factor:.2f}
- Sharpe Ratio: {metrics.sharpe_ratio:.2f}
- Max Drawdown: {metrics.max_drawdown_pct:.2f}%

## Stop-Loss Analysis
- Systematic Wear: {len(sl[StopLossClassification.SYSTEMATIC_WEAR])}
- Logical Failure: {len(sl[StopLossClassification.LOGICAL_FAILURE])}

## Evolution Notes
{evolution_notes if evolution_notes else "No evolution actions taken."}
"""
    return summary
