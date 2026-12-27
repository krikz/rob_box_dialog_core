"""Порт исполнителя тулов: какие тулы есть (``discover``), выполнить вызов модели (``execute``), закрыться (``aclose``).

Вызов и ответ — ``ToolCall``/``ToolResult`` из ``rob_box_llm``. :class:`FakeToolProvider` — словарь «имя → функция» в
памяти: для тестов и для оператора без тулов (``tool_provider=fake`` у супервизора робота).
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping

from rob_box_llm.provider import ToolCall, ToolResult


@dataclass(frozen=True)
class ToolSpec:
    """Description of a single tool exposed by a provider.

    ``parameters`` is the JSON Schema dict that the LLM uses to
    decide what to call. ``name`` is the canonical identifier.
    """

    name: str
    description: str
    parameters: Mapping[str, Any] = field(default_factory=dict)


ToolHandler = Callable[[Mapping[str, Any]], Awaitable[Any] | Any]
"""A tool callable. Either sync or async; the framework awaits the.
result if it's awaitable."""


class ToolProvider(abc.ABC):
    """Abstract tool executor."""

    name: str = "abstract"

    @abc.abstractmethod
    async def discover(self) -> tuple[ToolSpec, ...]:
        """Return the tool specs that this provider currently exposes."""

    @abc.abstractmethod
    async def execute(self, call: ToolCall) -> ToolResult:
        """Execute ``call`` and return a :class:`ToolResult`.

        Raises :class:`ToolExecutionError` for transport-level
        failures (timeout, connection, schema mismatch). Function-
        level errors should be returned as ``ToolResult`` with
        ``is_error=True`` so the LLM can adjust.
        """

    async def aclose(self) -> None:
        """Release resources. Default no-op."""
        return None


class ToolExecutionError(Exception):
    """Raised when a :class:`ToolProvider` cannot deliver a call.

    Distinct from a tool-level failure (which becomes a
    ``ToolResult(is_error=True)``): this is a transport / wiring problem.
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        call: ToolCall | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.call = call


class FakeToolProvider(ToolProvider):
    """Тулы в памяти: имя → (описание, функция), из конструктора или :meth:`register`. По умолчанию — ни одного."""

    name = "fake"

    def __init__(
        self,
        tools: Mapping[str, tuple[ToolSpec, ToolHandler]] | None = None,
    ) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = dict(tools or {})

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        """Register a tool; the same name silently replaces the earlier one."""
        self._tools[spec.name] = (spec, handler)

    async def discover(self) -> tuple[ToolSpec, ...]:
        """Return every registered tool's spec."""
        return tuple(spec for spec, _ in self._tools.values())

    async def execute(self, call: ToolCall) -> ToolResult:
        """Run ``call`` against the matching handler and stringify the result."""
        entry = self._tools.get(call.name)
        if entry is None:
            return ToolResult(
                tool_call_id=call.id,
                content=f"unknown tool: {call.name}",
                is_error=True,
            )
        _spec, handler = entry
        try:
            result = handler(dict(call.arguments))
            if hasattr(result, "__await__"):
                result = await result
        except Exception as exc:  # noqa: BLE001 — wrap into a ToolResult
            return ToolResult(
                tool_call_id=call.id,
                content=f"{type(exc).__name__}: {exc}",
                is_error=True,
            )
        return ToolResult(
            tool_call_id=call.id,
            content=_stringify(result),
            is_error=False,
        )


def _stringify(value: Any) -> str:
    """Coerce a tool return value into a string for the LLM.

    Plain strings pass through; everything else is ``repr()``'d.
    """
    if isinstance(value, str):
        return value
    return repr(value)


__all__ = [
    "ToolSpec",
    "ToolHandler",
    "ToolProvider",
    "FakeToolProvider",
    "ToolExecutionError",
]
