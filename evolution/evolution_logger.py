from datetime import datetime, timezone
from pathlib import Path


class EvolutionLogger:
    def __init__(self, log_path: str = "data_files/evolution_log.md"):
        self._path = Path(log_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._path.write_text("# Evolution Log\n\nAutonomous strategy evolution journal.\n\n", encoding="utf-8")

    def log(self, message: str, section: str = "General") -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        entry = f"\n## [{ts}] {section}\n\n{message}\n"
        with open(self._path, "a", encoding="utf-8") as f:
            f.write(entry)

    def log_promotion(self, candidate, comparison) -> None:
        entry = f"""**Action**: promotion
**From**: {comparison.get('old_version', 'unknown')}
**To**: {comparison.get('new_version', 'unknown')}
**Trigger**: {comparison.get('trigger', 'N/A')}

### Backtest Results
| Metric | Old | New |
|--------|-----|-----|
| Win Rate | {comparison.get('old_win_rate', 'N/A')}% | {comparison.get('new_win_rate', 'N/A')}% |
| Sharpe | {comparison.get('old_sharpe', 'N/A')} | {comparison.get('new_sharpe', 'N/A')} |
| Max DD | {comparison.get('old_max_dd', 'N/A')}% | {comparison.get('new_max_dd', 'N/A')}% |
"""
        self.log(entry, "Strategy Promotion")

    def log_rejection(self, candidate, comparison) -> None:
        entry = f"""**Action**: rejection
**Candidate**: {comparison.get('new_version', 'unknown')}
**Reason**: Candidate did not outperform current strategy in backtest
"""
        self.log(entry, "Strategy Rejection")

    def log_micro_review(self, symbol: str, regime_match: bool, notes: str) -> None:
        status = "MATCH" if regime_match else "MISMATCH"
        entry = f"""**Symbol**: {symbol}
**Regime**: {status}
**Notes**: {notes}
"""
        self.log(entry, "Micro Review")

    def read_last_entry(self) -> str:
        if not self._path.exists():
            return ""
        content = self._path.read_text(encoding="utf-8")
        sections = content.split("## ")
        if len(sections) > 1:
            return "## " + sections[-1]
        return content
