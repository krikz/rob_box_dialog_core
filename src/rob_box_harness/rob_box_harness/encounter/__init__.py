"""Кто сейчас рядом («Встреча», rob_box_project#2442).

:class:`EncounterSeam` — одна текущая встреча: каналы (голос, лицо), уверенность, когда видели в прошлый раз. Пишет в
него и читает ``mcp_server`` робота. Замысел ADR-0096 — отдельный процесс и несколько встреч сразу — снят: хватило
одного шва в процессе.
"""

from __future__ import annotations

from rob_box_harness.encounter.base import (
    DEFAULT_PRESENCE_TIMEOUT_SEC,
    Encounter,
    EncounterChannel,
    EncounterSeam,
)

__all__ = [
    "DEFAULT_PRESENCE_TIMEOUT_SEC",
    "Encounter",
    "EncounterChannel",
    "EncounterSeam",
]
