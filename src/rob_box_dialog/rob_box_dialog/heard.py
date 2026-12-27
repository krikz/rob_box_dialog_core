"""Починка распознанной речи и переспрос стопа по гипотезам STT — до Tier-1 и до модели (ADR-0148: решает код).

STT искажает ключевые слова команд: «Робот, всё, глуши» на марафоне 23.10 пришло как «робот всох в глуши» (n712) —
модель приняла фразу за реплику, стопа не было, музыка играла дальше. :func:`repair` заменяет НАЧАЛО команды (первые
слова после вейка), если оно ровно совпадает с известным искажением из таблицы
:data:`rob_box_dialog.knowledge.HEARD_FIXES`: формы только из живых логов, слова целиком (нижний регистр, ё → е,
знаки между словами не в счёт). В любом месте команды чинятся несуществующие слова
(:data:`~rob_box_dialog.knowledge.HEARD_WORDS`: «семерой» → «химерой») и «говорю» перед словом о том, как говорить
(:data:`~rob_box_dialog.knowledge.HEARD_SPEAK`: «говорю нормально» → «говори нормально»). Угадывания нет: слова не из
таблиц и искажение не в начале команды остаются как есть, похожее слово не подбирается.

Шаг C2 (#4017): когда реплика — ясный стоп Tier-1, а другие гипотезы STT (``alternatives``) расходятся со
стоп-смыслом распознанного текста (один вариант — ясный стоп, другой — нет), код **не** исполняет стоп и не
говорит «выполнил», а возвращает структурный переспрос (:func:`stop_reask_phrase`). Детектор стопа — тот же
:func:`rob_box_dialog.words.stop_verdict`, что у Tier-1 и перебивания. Порога confidence нет: без альтернатив
поведение как раньше. Платное/необратимое — не этот шаг.

Единственная точка починки — адресация (``address.decide``): починенный текст видят и Tier-1, и модель; Telegram и
оператор печатают текст сами, их реплики не чинятся. Переспрос стопа по гипотезам — ход (``turn.turn_work``).
Другие закрытые словари искажений живут у своих решений: искажённый вейк — ``words.slipped_wake_rest``
(``WAKE_SLIP_*``), имена движков музыки — ``rob_box_music.knowledge.MUSIC_ENGINES``.

Чистый модуль: :mod:`.knowledge`, :mod:`.words`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from rob_box_dialog.knowledge import (
    HEARD_FIXES,
    HEARD_SPEAK,
    HEARD_SPEAK_GAP,
    HEARD_SPEAK_HOW,
    HEARD_SPEAK_TOLD,
    HEARD_WORDS,
    PROSODY_NORMAL_STEMS,
    VOICE_ENGINE_STEMS,
    VOICE_NOUN_STEM,
    VOICE_STEP_STEMS,
    VOLUME_STEMS,
)
from rob_box_dialog.words import STOP_CLEAR, stop_verdict

#: Метка строки лога хода о починке (что было → что стало): корпус искажений и живая проверка.
HEARD_MARK = "🩹 [heard]"
#: Причина хода: стоп не исполнен — гипотезы STT расходятся со стоп-смыслом (#4017 C2).
STOP_REASK_REASON = "stt_stop_reask"
#: Виды Tier-1, для которых C2 смотрит расхождение гипотез (тот же набор, что ``interrupt._STOP_KINDS``).
STOP_REASK_KINDS: Tuple[str, ...] = ("stop_all", "stop_speech", "silence")

_TOKEN = re.compile(r"[\w-]+")
#: Длинные искажения раньше коротких: общее начало не съедает более полное совпадение.
_FIXES = tuple(sorted(HEARD_FIXES.items(), key=lambda item: -len(item[0])))
#: Начала слов о том, КАК говорить: после них «говорю» — это «говори» (:func:`_asks_to_speak`).
_HOW: Tuple[str, ...] = (*HEARD_SPEAK_HOW, *HEARD_WORDS, VOICE_NOUN_STEM, *PROSODY_NORMAL_STEMS, *VOICE_STEP_STEMS,
                         *VOICE_ENGINE_STEMS, *VOLUME_STEMS["louder"], *VOLUME_STEMS["quieter"])


@dataclass(frozen=True)
class Repaired:
    """Текст команды после починки и что починено (``«всох в глуши» → «всё, глуши»``); не чинилось — ``fixes`` пуст."""

    text: str
    fixes: Tuple[str, ...] = ()


def repair(text: str) -> Repaired:
    """Начало команды — известное искажение STT (:data:`~rob_box_dialog.knowledge.HEARD_FIXES`) → что сказано; слово,
    которого не бывает (:data:`~rob_box_dialog.knowledge.HEARD_WORDS`), и «говорю» вместо «говори»
    (:func:`_asks_to_speak`) — где бы ни стояли. Не совпало — текст как есть."""
    source = text or ""
    spans = tuple(_TOKEN.finditer(source))
    words = tuple(span.group(0).lower().replace("ё", "е") for span in spans)
    changes = []
    for heard, said in _FIXES:
        if words[: len(heard)] == heard:
            changes.append((spans[0].start(), spans[len(heard) - 1].end(), said))
            break
    taken = changes[0][1] if changes else 0
    changes += [(*span.span(), HEARD_WORDS.get(word, HEARD_SPEAK[1]))
                for at, (span, word) in enumerate(zip(spans, words))
                if span.start() >= taken and (word in HEARD_WORDS or _asks_to_speak(words, at))]
    fixes = tuple(f"«{source[start:end]}» → «{said}»" for start, end, said in changes)
    for start, end, said in reversed(changes):
        source = source[:start] + said + source[end:]
    return Repaired(source, fixes)


def _asks_to_speak(words: Sequence[str], at: int) -> bool:
    """На месте ``at`` стоит «говорю», а дальше сказано, как говорить («говорю чуть медленнее», «говорю голосом …»):
    это просьба «говори», недослышанная распознавателем. «Я говорю медленнее» — рассказ."""
    if words[at] != HEARD_SPEAK[0] or (at and words[at - 1] in HEARD_SPEAK_TOLD):
        return False
    how = next((word for word in words[at + 1:] if word not in HEARD_SPEAK_GAP), "")
    return how.startswith(_HOW)


def is_clear_stop(text: str, wake_words: Optional[Sequence[str]] = None) -> bool:
    """Ясная стоп-команда по :func:`~rob_box_dialog.words.stop_verdict` (тот же детектор, что Tier-1)."""
    return stop_verdict(text or "", wake_words) == STOP_CLEAR


def stop_hypotheses_diverge(
    text: str,
    alternatives: Sequence[str] = (),
    wake_words: Optional[Sequence[str]] = None,
) -> bool:
    """Распознанный текст и хотя бы одна альтернатива STT расходятся: один — ясный стоп, другой — нет.

    Без альтернатив — ``False`` (поведения не меняем; confidence порогом не сравниваем).
    """
    if not alternatives:
        return False
    primary = is_clear_stop(text, wake_words)
    return any(is_clear_stop(alt, wake_words) != primary for alt in alternatives)


def should_reask_stop(
    kind: str,
    text: str,
    alternatives: Sequence[str] = (),
    wake_words: Optional[Sequence[str]] = None,
) -> bool:
    """Ясный стоп Tier-1 (``kind`` из :data:`STOP_REASK_KINDS`) и гипотезы расходятся → переспрос вместо стопа."""
    return kind in STOP_REASK_KINDS and stop_hypotheses_diverge(text, alternatives, wake_words)


def stop_reask_phrase(text: str) -> str:
    """Фраза переспроса стопа кодом из распознанного текста (не модель): «Я услышал «X» — ты про стоп?»."""
    heard = (text or "").strip() or "…"
    return f"Я услышал «{heard}» — ты про стоп?"


__all__ = [
    "HEARD_MARK",
    "STOP_REASK_KINDS",
    "STOP_REASK_REASON",
    "Repaired",
    "is_clear_stop",
    "repair",
    "should_reask_stop",
    "stop_hypotheses_diverge",
    "stop_reask_phrase",
]
