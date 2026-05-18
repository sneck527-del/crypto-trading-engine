import importlib
import logging
from pathlib import Path
from typing import Type

from strategy.base import StrategyBase

logger = logging.getLogger(__name__)


class StrategyRegistry:
    def __init__(self):
        self._versions: dict[str, Type[StrategyBase]] = {}
        self._active_version: str = "v9"

    def register(self, strategy_class: Type[StrategyBase]) -> None:
        key = strategy_class.version if hasattr(strategy_class, "version") else "unknown"
        instance = strategy_class()
        key = instance.version
        self._versions[key] = strategy_class
        logger.info(f"Registered strategy: {instance.name} {key}")

    def get_active(self) -> Type[StrategyBase]:
        if self._active_version in self._versions:
            return self._versions[self._active_version]
        if self._versions:
            return next(iter(self._versions.values()))
        from strategy.v1_volatility_breakout import VolatilityBreakoutV1
        return VolatilityBreakoutV1

    def set_active(self, version: str) -> None:
        if version not in self._versions:
            raise ValueError(f"Strategy version '{version}' not registered. Available: {list(self._versions.keys())}")
        self._active_version = version

    def list_versions(self) -> list[dict]:
        result = []
        for version, cls in self._versions.items():
            instance = cls()
            result.append({
                "version": version,
                "name": instance.name,
                "active": version == self._active_version,
                "description": instance.describe(),
            })
        return result

    def promote(self, new_version: str, reason: str, backtest_results: dict) -> None:
        if new_version not in self._versions:
            raise ValueError(f"Cannot promote unregistered version '{new_version}'")
        old_version = self._active_version
        self._active_version = new_version

        cls = self._versions[new_version]
        instance = cls()
        _update_active_strategy_file(cls, instance)

        logger.info(f"Promoted strategy: {old_version} -> {new_version}. Reason: {reason}")

    def auto_discover(self) -> None:
        strategy_dir = Path(__file__).parent
        for filepath in strategy_dir.glob("v*_*.py"):
            module_name = filepath.stem
            try:
                module = importlib.import_module(f"strategy.{module_name}")
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if (isinstance(attr, type)
                            and issubclass(attr, StrategyBase)
                            and attr is not StrategyBase):
                        self.register(attr)
            except Exception as e:
                logger.warning(f"Failed to import strategy module {module_name}: {e}")


def _update_active_strategy_file(strategy_class: Type[StrategyBase], instance: StrategyBase) -> None:
    module_path = strategy_class.__module__
    class_name = strategy_class.__name__
    content = f"# AUTO-GENERATED — do not edit manually\nfrom {module_path} import {class_name}\n\nActiveStrategy = {class_name}\n"
    filepath = Path(__file__).parent / "active_strategy.py"
    filepath.write_text(content, encoding="utf-8")
