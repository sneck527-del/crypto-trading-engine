import re
from pathlib import Path


class AuditScanner:
    API_KEY_PATTERNS = [
        re.compile(r'[A-Za-z0-9]{64}'),
        re.compile(r'0x[a-fA-F0-9]{64}'),
    ]

    EXCHANGE_KEY_PREFIXES = {
        "okx": re.compile(r'^[a-fA-F0-9\-]{36}$'),
    }

    def scan_file(self, filepath: Path) -> list[re.Match]:
        matches = []
        try:
            text = filepath.read_text(encoding="utf-8", errors="ignore")
            for pattern in self.API_KEY_PATTERNS:
                for m in pattern.finditer(text):
                    matches.append(m)
        except Exception:
            pass
        return matches

    def scan_directory(self, dirpath: Path, extensions: tuple[str, ...] = (".log", ".csv", ".json", ".md")) -> dict[Path, list[re.Match]]:
        results = {}
        for filepath in dirpath.rglob("*"):
            if filepath.suffix in extensions:
                matches = self.scan_file(filepath)
                if matches:
                    results[filepath] = matches
        return results
