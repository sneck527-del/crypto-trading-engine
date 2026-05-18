import csv
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


def atomic_write_json(filepath: Path, data: dict | list) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    tmp = filepath.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
    os.replace(tmp, filepath)


def atomic_write_text(filepath: Path, text: str) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    tmp = filepath.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, filepath)


def append_csv(filepath: Path, row: dict) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    file_exists = filepath.exists()
    with open(filepath, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def read_csv(filepath: Path) -> pd.DataFrame:
    if not filepath.exists():
        return pd.DataFrame()
    return pd.read_csv(filepath, parse_dates=True)


def read_json(filepath: Path) -> dict | list:
    if not filepath.exists():
        return {}
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def save_parquet(filepath: Path, df: pd.DataFrame) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(filepath, index=False)


def load_parquet(filepath: Path) -> pd.DataFrame:
    if not filepath.exists():
        return pd.DataFrame()
    return pd.read_parquet(filepath)
