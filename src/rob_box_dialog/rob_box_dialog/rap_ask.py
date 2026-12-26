"""Рэп словами человека (rob_box_project#5542, шаг 4): без подложки и голосом Химеры.

* «зачитай рэп акапелла», «… без бита» — читает робот, подложки нет (:func:`acapella_rap`). «Акапелла» — слово хора, и
  просьба уходила в хор; на «без бита» форма хода бит всё равно ставила.
* «зачитай рэп химерой», «… детской химерой» — читает голос Химеры (:func:`chimera_rap`, :func:`chimera_voice`). Раньше
  такая просьба требовала от ``chimera_perform`` пения, которого в поставке нет, и рэпа не было вовсе. Модель видит
  заказ без этих слов (:func:`rap_order`).

Слова — таблицами, без модели и регулярок (ADR-0148).
"""

from __future__ import annotations

from typing import FrozenSet, List, Mapping, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens, without_forms

#: Рэп в просьбе: дополнение и глаголы, которые рэп и значат.
RAP_WORDS: FrozenSet[str] = frozenset(("рэп", "рэпчик", "рэпчину", "рэпак", "рэпом", "реп", "репчик"))
RAP_VERBS: FrozenSet[str] = frozenset(("порепь", "порэпь", "порепьте", "порэпьте", "зарепь", "зарэпь"))
#: Глаголы, которыми просят включить чужой рэп, а не прочитать свой.
PLAY_VERBS: FrozenSet[str] = frozenset((
    "включи", "включите", "включить", "вруби", "врубай", "запусти", "поставь", "поставьте", "сыграй", "сыграйте",
    "сыграть", "найди", "скачай", "сгенерируй"))
#: Без инструментов вовсе и без подложки. Длинные формы раньше коротких: уходят целиком.
ACAPELLA_FORMS: Tuple[str, ...] = (
    "а капелла", "а капеллу", "а капельно", "а капельный", "акапелла", "акапеллу", "акапеллой", "акапельно",
    "акапельный")
NO_BACKING_FORMS: Tuple[str, ...] = tuple(
    f"без {what}" for what in ("бита", "музыки", "подложки", "минуса", "аккомпанемента", "сопровождения", "битбокса"))
#: Рэп читают несколько голосов: «зачитай рэп толпой». Без слова «рэп» это другое: сказка разными голосами — по ролям.
CREW_FORMS: Tuple[str, ...] = (
    "разными голосами", "несколькими голосами", "всей толпой", "толпой", "всей бандой", "бандой", "всей командой",
    "командой", "по очереди")
#: Реплика без глагола просьбы («рэп без бита», «робот, рэп химерой») — не длиннее стольких слов.
BARE_WORDS_MAX = 4
#: Отказ и стоп. «Без» среди них нет: «без бита» — просьба.
_REFUSALS: FrozenSet[str] = frozenset(kn.BEATBOX_REFUSALS) - {"без"}
#: Хор: «зачитай рэп хором акапелла» — ему.
_CHOIR_STEM = "хор"
#: Слово рядом с Химерой → её тело (:data:`rob_box_dialog.knowledge.CHIMERA_VOICES`); не названо — мужское.
_BODY_STEMS: Mapping[str, Tuple[str, ...]] = {
    "child": ("детск", "ребен", "мальчи", "девочк", "малыш"),
    "female": ("женск", "женщин", "девуш", "девич"),
}
#: Слова о голосе Химеры, кроме её имени: «голосом детской химеры».
_VOICE_STEMS: Tuple[str, ...] = ("голос", "мужск", *(stem for stems in _BODY_STEMS.values() for stem in stems))
#: «Рэп про химеру» — это тема, а не голос.
_THEME_LEADS: FrozenSet[str] = frozenset(("про", "о", "об", "обо"))


def acapella_rap(text: str) -> bool:
    """Робота просят прочитать рэп без подложки: «зачитай рэп акапелла», «зачитай акапеллу рэп», «рэп без бита». Не
    просьба: вопрос («как читать рэп без бита»), отказ, рассказ, чужая запись («включи рэп без музыки»); хор — хору."""
    tokens = name_tokens(text or "")
    if any(token.startswith(_CHOIR_STEM) for token in tokens):
        return False
    return _rap_asked(tokens) and without_forms(text, ACAPELLA_FORMS + NO_BACKING_FORMS)[1]


def crew_rap(text: str) -> bool:
    """Рэп просят прочитать несколькими голосами: «зачитай рэп толпой», «давай рэп разными голосами». Читает хор
    (:func:`rob_box_dialog.choir_ask.choir_rap`)."""
    return _rap_asked(name_tokens(text or "")) and without_forms(text or "", CREW_FORMS)[1]


def chimera_rap(text: str) -> bool:
    """Рэп просят голосом Химеры: «зачитай рэп химерой», «давай рэпчик голосом химеры»."""
    return kn.chimera_named(text) and _rap_asked(name_tokens(text or ""))


def chimera_voice(text: str) -> str:
    """Голос каталога, которым просят читать: «… химерой» — мужская Химера, «… детской химерой» — детская; Химера не
    названа — пусто."""
    if not kn.chimera_named(text):
        return ""
    tokens = name_tokens(text or "")
    named = (body for body, stems in _BODY_STEMS.items() if any(token.startswith(stems) for token in tokens))
    return kn.CHIMERA_VOICES[next(named, "male")]


def rap_order(text: str) -> str:
    """Заказ рэпа для модели: голос Химеры из него вычеркнут. Его уже выбрал код (:func:`chimera_voice`), а модель
    принимала его за тему: «зачитай рэп химерой про кота» — «я зову его химерой — наполовину он» (набор №27, 26.12).
    «Рэп химерой про химеру» тему сохраняет; просьба без Химеры — как сказана."""
    if not chimera_rap(text):
        return text
    kept: List[str] = []
    for word in text.split():
        if not _bare(word).startswith(kn.CHIMERA_STEM):
            kept.append(word)
            continue
        end = len(kept)
        while end and _bare(kept[end - 1]).startswith(_VOICE_STEMS):
            end -= 1
        if end and _bare(kept[end - 1]) in _THEME_LEADS:
            kept.append(word)
        else:
            del kept[end:]
    return " ".join(kept)


def _bare(word: str) -> str:
    """Слово без знаков препинания, строчными."""
    return " ".join(name_tokens(word))


def _rap_asked(tokens: Sequence[str]) -> bool:
    """Рэп назван, и его просят прочитать."""
    words = set(tokens)
    if not words & (RAP_WORDS | RAP_VERBS) or words & (_REFUSALS | PLAY_VERBS | set(kn.QUESTION_LEADS)):
        return False
    asked = words & (RAP_VERBS | set(kn.BEATBOX_ASK_VERBS)) or any(map(kn.imperative_verb, tokens[:2]))
    return bool(asked) or len(tokens) <= BARE_WORDS_MAX


__all__ = ["ACAPELLA_FORMS", "BARE_WORDS_MAX", "CREW_FORMS", "NO_BACKING_FORMS", "PLAY_VERBS", "RAP_VERBS", "RAP_WORDS",
           "acapella_rap", "chimera_rap", "chimera_voice", "crew_rap", "rap_order"]
