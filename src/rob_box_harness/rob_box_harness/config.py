"""Настройки провайдера LLM. Собирает их хост, читают обёртки провайдеров (:mod:`.providers`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class LLMConfig:
    """Configuration for the LLMProvider port."""

    provider: str
    model: str | None = None
    fallback: tuple[str, ...] = ()
    temperature: float | None = None
    max_tokens: int | None = None
    timeout_s: float | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)
    api_key: str | None = None  # may be set via ENV; never serialised


__all__ = ["LLMConfig"]
