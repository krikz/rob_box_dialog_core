"""Ошибки пакета: битая настройка провайдера или таблицы. Сами отказы провайдеров — в ``rob_box_llm.errors``."""

from __future__ import annotations


class HarnessError(Exception):
    """Общий предок ошибок пакета; ``harness`` — чья настройка, если известно."""

    def __init__(self, message: str, *, harness: str | None = None) -> None:
        super().__init__(message)
        self.harness = harness


class ConfigError(HarnessError):
    """Настройка неполна или противоречива: нет ключа, чужое имя провайдера, битая таблица. ``section`` — где именно
    (``llm.provider``)."""

    def __init__(
        self,
        message: str,
        *,
        harness: str | None = None,
        section: str | None = None,
    ) -> None:
        super().__init__(message, harness=harness)
        self.section = section


__all__ = ["ConfigError", "HarnessError"]
