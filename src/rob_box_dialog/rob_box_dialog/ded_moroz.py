"""Дед Мороз для робота настоящий: рядом могут стоять дети.

Проба колонки 29.12.2026: на «Дед Мороз настоящий?» модель ответила «А подарки под ёлку кладут те, кто его любит». Робот тоже
говорит с детьми. Правилу в системном промпте места нет (занято 3989 токенов из 4000), да и спрашивают об этом несколько
недель в году. Поэтому код (ADR-0148) дописывает пометку к реплике, только когда речь о нём - в ней самой или в последних
словах разговора: «а он настоящий?». Чистый модуль.
"""

from __future__ import annotations

from typing import Any, Sequence

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import has_form, has_word


def mentioned(text: str) -> bool:
    """Речь о Деде Морозе, Снегурочке, Санте или о подарках под ёлкой."""
    himself = has_form(text, kn.DED_FORMS) and has_form(text, kn.MOROZ_FORMS)
    presents = has_word(text, kn.PRESENT_STEMS) and has_form(text, kn.UNDER_THE_TREE_FORMS)
    return himself or presents or has_word(text, kn.SNEGUROCHKA_STEMS) or has_form(text, kn.SANTA_FORMS)


def note(text: str, past: Sequence[Any], agent: str) -> str:
    """Пометка к реплике ``text`` Личности; ``past`` - окно прошлых ходов (``turn_log.WindowEntry``). О нём не говорят, а чат
    и ТАРС ведёт взрослый - пусто."""
    if agent != kn.AGENTS[0]:
        return ""
    recent = (entry.text() for entry in past[-kn.DED_MOROZ_RECENT:])
    return kn.DED_MOROZ_NOTE if mentioned(text) or any(map(mentioned, recent)) else ""


__all__ = ["mentioned", "note"]
