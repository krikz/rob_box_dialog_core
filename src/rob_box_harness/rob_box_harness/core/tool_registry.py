"""``ToolRegistry`` — тулы, которые видит модель: вид на каталог :mod:`rob_box_core.tool_catalog`, без ROS.

Своих описаний и схем здесь нет и быть не должно: два списка уже расходились. Модели ``navigate_to_waypoint`` обещал
параметр ``name``, а исполнитель ждал ``waypoint`` — ни одна её поездка не проходила проверку; 13 тулов робота модель
не видела вовсе.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Mapping

from rob_box_core.tool_catalog import (
    ToolCatalogEntry,
    llm_visible_tools,
    operator_visible_tools,
    telegram_visible_tools,
    tools_for_skill,
)
from rob_box_harness.tools import ToolHandler, ToolSpec

__all__ = ["ToolRegistry", "ToolSpec", "ToolHandler", "spec_from_catalog"]


# ---------------------------------------------------------------------------
# Default handler — every tool's handler can be replaced via register().
# ---------------------------------------------------------------------------


async def _default_handler(args: Mapping[str, Any]) -> dict[str, Any]:
    """Default no-op handler used at registry-construction time.

    Real handlers (ROS2 bridges, MCP adapters) are wired in by the caller.
    The default returns the arguments dict unchanged so callers can still
    ``discover()`` the registry without crashing.
    """
    return dict(args)


def spec_from_catalog(entry: ToolCatalogEntry) -> ToolSpec:
    """Convert a catalog entry into the harness's :class:`ToolSpec`."""
    return ToolSpec(
        name=entry.name,
        description=entry.description,
        parameters=dict(entry.parameters),
    )


class ToolRegistry:
    """Manifest registry of the dialogue tools offered to the LLM.

    Each tool is a (spec, handler) pair. The handler can be replaced via
    :meth:`register` (with ``override=True``) — production wires in
    :class:`ROSMCPToolProvider` handlers, tests register mocks.

    The registry is a plain Python class (not a :class:`ToolProvider`
    subclass) so it can be reused as a manifest source by *any*
    :class:`ToolProvider` implementation.

    Only ``llm_visible`` catalog entries are pre-registered. A tool hidden
    from the LLM stays executable over ``/mcp/execute`` but must never
    appear in ``tools=`` — the LLM picking a dead tool is a user-visible
    failure (see ``generate_music``, whose MiniMax backend returns 410).
    """

    name = "tool_registry"

    def __init__(self, *, for_operator: bool = False, for_telegram: bool = False) -> None:
        # ``for_operator`` — реестр ТАРС: llm-видимые ∪ operator_visible
        # (issue #3305); ``for_telegram`` — агент чата: llm-видимые ∪ telegram_visible
        # (``say_aloud``, PR-12b). По умолчанию — только то, что видит личность.
        source = (operator_visible_tools() if for_operator
                  else telegram_visible_tools() if for_telegram else llm_visible_tools())
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {
            entry.name: (spec_from_catalog(entry), _default_handler)
            for entry in source
        }

    # ---- read API -------------------------------------------------------

    def list_tools(
        self,
        *,
        skills: "tuple[str, ...] | None" = None,
    ) -> tuple[ToolSpec, ...]:
        """Return registered tool specs.

        ``skills=None`` (default) returns everything, which is today's
        behaviour and what the LLM sees while tool-narrowing is off.

        Passing ``skills`` narrows the result to the tools of those
        domain skills plus ``core`` — the Move B path. Only tools that are
        actually registered here are returned, so a handler replaced via
        :meth:`register` keeps working.

        :raises KeyError: on an unknown skill name (never silently empty —
            an empty tool list reaches the LLM as "нет такой функции").
        """
        if skills is None:
            return tuple(spec for spec, _ in self._tools.values())
        wanted = {entry.name for entry in tools_for_skill(*skills)}
        return tuple(
            spec
            for name, (spec, _) in self._tools.items()
            if name in wanted
        )

    def get(self, name: str) -> ToolSpec:
        """Return the spec for ``name``.

        :raises KeyError: if ``name`` is not registered.
        """
        entry = self._tools.get(name)
        if entry is None:
            raise KeyError(f"tool {name!r} is not registered")
        return entry[0]

    def get_handler(self, name: str) -> ToolHandler:
        """Return the handler for ``name``.

        :raises KeyError: if ``name`` is not registered.
        """
        entry = self._tools.get(name)
        if entry is None:
            raise KeyError(f"tool {name!r} is not registered")
        return entry[1]

    # ---- write API ------------------------------------------------------

    def register(
        self,
        spec: ToolSpec,
        handler: ToolHandler,
        *,
        override: bool = False,
    ) -> None:
        """Register a new (or replace an existing) tool.

        :raises ValueError: if ``name`` is already registered and
            ``override=False`` (the default — prevents accidental
            clobbering of the pre-registered manifests).
        """
        if spec.name in self._tools and not override:
            raise ValueError(
                f"tool {spec.name!r} is already registered; "
                "pass override=True to replace it"
            )
        self._tools[spec.name] = (spec, handler)
