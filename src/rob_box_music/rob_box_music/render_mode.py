"""Способ играть словами (#6949, решение Шифу 24.12): «сегодня всё вживую», «дальше готовые», «чередуй».

Музыку робот играет сам, живым кодом (синтез), или ставит готовые записи (кэш и генерация). Закрытая грамматика
(ADR-0148 п.2): слова — таблицы ``knowledge.RENDER_SIDES`` (способы) и ``knowledge.RENDER_SPEECH`` (отказ, «дальше»,
«сегодня», глаголы…), живой код называют ещё слова движка (``knowledge.MUSIC_ENGINES``); слово вне таблиц — чужое.
Реплика читается по шагам:

* :func:`_marks` — слова реплики видами таблиц (длинная запись побеждает);
* :func:`_pieces` — куски между чужими словами: «ты диджей, сегодня всё вживую» — способ во втором;
* :func:`_counted` — слабому слову способа нужна опора: «живой режим», «дальше готовые», но не «ты живой»;
* :func:`_refused` — от чего в части куска отказались: «без готовых», «вживую не надо»;
* :func:`_settled` — способ куска: названный, оставшийся после отказа, оба сразу — вперемешку.

:func:`render_ask` читает способ в любой реплике (для тулов музыки), :func:`blank_render` — та же реплика без слов о
способе (они не тема сета), :func:`render_route` — путь хода, когда реплика вся о способе играть: заказ собирает код,
модель не нужна.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import groupby
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from . import knowledge as kn
from .source import SYNTH, _is_word, _phrase, engine_places, engine_route, phrase_spans
from .track_edit import asks

#: Голова id пути хода «способ играть»: ``render:live``, ``render:ready``, ``render:mix``.
RENDER_ROUTE = "render"

#: Виды меток сверх видов ``RENDER_SPEECH``: способ, знак препинания, чужое слово; служебное слово есть и там.
SIDE, SIGN, OTHER, SPARE = "side", "sign", "other", "spare"
#: Конец предложения.
_ENDS = frozenset(".!?;")
_BOTH = frozenset({kn.RENDER_LIVE, kn.RENDER_READY})
_VERBS = frozenset({"order", "switch", "play", "together", "back"})
_INFINITIVES = ("ть", "ться", "йти")
#: С ними «?» — просьба, а не вопрос: «можешь играть вживую?».
_ASKING = _VERBS | {"please", "come"}
#: Опора слабого слова способа: «живой режим», «поставь готовый трек»; словам «живые», «готовые» хватает и «дальше».
_PROP_ONE = _VERBS | {"music", "set", "regime"}
_PROP_MANY = _PROP_ONE | {"come", "next", "now", "enough", "tired", "please", "turn", "without"}
#: Способ надолго, а не на один заказ.
_LASTING = frozenset({"next", "now", "back", "regime", "total", "enough", "tired"})
#: Слова, что стоят при способе и уходят из заказа вместе с ним (:func:`blank_render`): «весь вечер вживую», «без
#: готовых», «один живой, один готовый». «Поставь», «сет», «треков» — сам заказ.
_ABOUT_THE_WAY = _LASTING | {SIDE, SPARE, "evening", "and", "either", "not", "without", "turn"}
#: Что стоит за словом способа, когда фраза о нём кончилась: «верни готовые и добавь баса».
_AFTER_THE_WAY = frozenset({SIGN, "and", "turn", "come"})
#: «Всё» перед ними — междометие: «всё, хватит готовых».
_AFTER_THAT_IS_ALL = frozenset({SIGN, "enough", "come", "tired"})


@dataclass(frozen=True)
class RenderAsk:
    """Способ играть из слов человека: ``mode`` — ``knowledge.RENDER_LIVE``, ``RENDER_READY`` или ``RENDER_MIX``;
    ``lasting`` — надолго («дальше», «теперь», «верни»), а не на один заказ; ``wide`` — на весь вечер, и сетам, и
    отдельным заказам; ``alone`` — чужих слов в реплике нет."""

    mode: str
    lasting: bool = False
    wide: bool = False
    alone: bool = False


@dataclass(frozen=True)
class _Mark:
    """Запись речи: вид, слова; у способа — какой он (``side``), множественное ли число, называет ли он себя сам."""

    kind: str
    words: Tuple[str, ...]
    side: str = ""
    many: bool = False
    firm: bool = False


@dataclass(frozen=True)
class _Reading:
    """Прочитанная реплика: ``kinds`` — виды её слов, ``sure`` — способ назван твёрдо («вживую», «живые и готовые»),
    ``many`` — названы «живые» или «готовые»."""

    ask: RenderAsk
    kinds: FrozenSet[str]
    sure: bool
    many: bool


# ── Слова → метки ─────────────────────────────────────────────────────────────────────────────────────────────

def _side_marks() -> List[_Mark]:
    out: List[_Mark] = []
    for side, words in kn.RENDER_SIDES.items():
        out += [_Mark(SIDE, tuple(entry.split()), side) for entry in words.one]
        out += [_Mark(SIDE, tuple(entry.split()), side, many=True) for entry in words.many]
        out += [_Mark(SIDE, tuple(entry.split()), side, firm=True) for entry in words.firm]
    return out


def _lexicon() -> Dict[Tuple[str, ...], _Mark]:
    """Запись речи (слова подряд) → метка; служебные слова правок («пожалуйста», «нам») служебные и здесь."""
    out = {mark.words: mark for mark in _side_marks()}
    for kind, entries in kn.RENDER_SPEECH.items():
        out.update({tuple(entry.split()): _Mark(kind, tuple(entry.split())) for entry in entries})
    topic = kn.EDIT_TOPIC
    for word in (*topic.address, *topic.fillers, *topic.lead_skip, *kn.LAYER_SPEECH["spare"]):
        out.setdefault((word,), _Mark(SPARE, (word,)))
    out.update({(sign,): _Mark(SIGN, (sign,)) for sign in ".,!?;:—–"})
    return out


_LEXICON = _lexicon()
_LONGEST = max(len(entry) for entry in _LEXICON)


def _engines(tokens: Sequence[str]) -> Dict[int, int]:
    """Где речь называет живой код словами движка: место первого слова → сколько слов. «Про синтезатор» — тема, а не
    способ; отрицание читает :func:`_refused`."""
    out: Dict[int, int] = {}
    start = 0
    for is_word, run in groupby(tokens, _is_word):
        words = list(run)
        if is_word:
            for key, first, end in engine_places(words, by_meaning=True):
                about = first and words[first - 1] in kn.ENGINE_TOPIC_LEADS
                if engine_route(key) == SYNTH and not about:
                    out[start + first] = end - first
        start += len(words)
    return out


def _entry(tokens: Sequence[str], at: int) -> _Mark:
    """Самая длинная запись таблиц с места ``at``; нет такой — чужое слово."""
    for size in range(min(_LONGEST, len(tokens) - at), 0, -1):
        mark = _LEXICON.get(tuple(tokens[at:at + size]))
        if mark is not None:
            return mark
    return _Mark(OTHER, (tokens[at],))


def _marks(text: str) -> List[_Mark]:
    tokens = _phrase(text).tokens
    engines = _engines(tokens)
    out: List[_Mark] = []
    at = 0
    while at < len(tokens):
        size = engines.get(at)
        mark = _Mark(SIDE, tokens[at:at + size], kn.RENDER_LIVE, firm=True) if size else _entry(tokens, at)
        out.append(mark)
        at += len(mark.words)
    return _in_place(out)


def _in_place(marks: Sequence[_Mark]) -> List[_Mark]:
    """Слова, чей вид решает место: «диджей» первым словом — обращение, дальше — чужое слово; «всё» первым словом
    предложения перед «хватит» — междометие."""
    out: List[_Mark] = []
    opening = True  # в предложении пока одни служебные слова
    for mark, after in zip(marks, [*marks[1:], None]):
        if mark.kind == "caller":
            called = all(before.kind in (SPARE, SIGN) for before in out)
            mark = replace(mark, kind=SPARE if called else OTHER)
        elif mark.words == ("все",) and opening and after is not None and after.kind in _AFTER_THAT_IS_ALL:
            mark = replace(mark, kind=SPARE)
        if mark.kind == SIGN:
            opening = opening or mark.words[0] in _ENDS
        else:
            opening = opening and mark.kind == SPARE
        out.append(mark)
    return out


def _question(text: str, marks: Sequence[_Mark]) -> bool:
    """Реплика спрашивает, а не просит: «это вживую?», «а как ты играешь вживую»."""
    kinds = {mark.kind for mark in marks}
    return asks(text) or (any(mark.words == ("?",) for mark in marks) and not kinds & _ASKING)


# ── Метки → способ ────────────────────────────────────────────────────────────────────────────────────────────

def _pieces(marks: Sequence[_Mark], alone: bool) -> List[List[_Mark]]:
    """Реплика по порядку: чужие слова и куски между ними (:func:`_counted`)."""
    out: List[List[_Mark]] = []
    left = len(marks)
    for foreign, run in groupby(marks, lambda mark: mark.kind == OTHER):
        piece = list(run)
        left -= len(piece)
        out.append(piece if foreign else _counted(piece, alone, ends=not left))
    return out


def _sides(marks: Sequence[_Mark]) -> FrozenSet[str]:
    return frozenset(mark.side for mark in marks if mark.kind == SIDE)


def _goes_on(island: Sequence[_Mark], at: int, ends: bool) -> bool:
    """«Добавь баса и дальше готовые»: рядом «дальше», «верни» или «теперь», а за словом способа — знак, «и» или конец
    реплики: оно не определение к чужому слову («дальше живые цветы», «теперь готовые к бою роботы»)."""
    closed = island[at + 1].kind in _AFTER_THE_WAY if at + 1 < len(island) else ends
    return island[at].many and closed and any(mark.kind in ("next", "back", "now") for mark in island)


def _propped(island: Sequence[_Mark], at: int, alone: bool, ends: bool) -> bool:
    """Слабое слово способа на месте ``at`` и правда о способе играть. Рядом с чужими словами — только «готовые
    треки», «из готовых» и «дальше готовые» (:func:`_goes_on`): «поставь живые песни Цоя» — о песнях; «ты сегодня
    живой» — о роботе."""
    mark = island[at]
    before = island[at - 1] if at else None
    after = island[at + 1] if at + 1 < len(island) else None
    if not alone:
        named = (after is not None and after.kind == "music") or (before is not None and before.words == ("из",))
        return (mark.side == kn.RENDER_READY and named) or _goes_on(island, at, ends)
    kinds = {other.kind for other in island}
    if mark.side == kn.RENDER_MIX:
        return True
    if "you" in kinds:
        return any(near is not None and near.kind in ("music", "set") for near in (before, after))
    return bool(kinds & (_PROP_MANY if mark.many else _PROP_ONE))


def _counted(island: Sequence[_Mark], alone: bool, ends: bool) -> List[_Mark]:
    """Кусок, где слово способа без опоры — служебное; ``ends`` — им реплика кончается."""
    both = _BOTH <= _sides(island)
    return [replace(mark, kind=SPARE)
            if mark.kind == SIDE and not (both or mark.firm or _propped(island, at, alone, ends)) else mark
            for at, mark in enumerate(island)]


def _opens(mark: _Mark, before: Sequence[_Mark]) -> bool:
    """Метка начинает новую часть куска: знак, «а», «давай», глагол в личной форме («готовых хватит играй вживую»),
    если перед ним нет «не»."""
    if mark.kind in (SIGN, "turn", "come"):
        return True
    if mark.kind not in _VERBS or mark.words[0].endswith(_INFINITIVES):
        return False
    return not before or before[-1].kind != "not"


def _parts(island: Sequence[_Mark]) -> List[List[_Mark]]:
    parts: List[List[_Mark]] = [[]]
    for mark in island:
        if _opens(mark, parts[-1]):
            parts.append([])
        parts[-1].append(mark)
    return parts


def _ahead(part: Sequence[_Mark], at: int) -> List[int]:
    """Способ, названный сразу за словом отказа, и перечисленные с ним через «и»."""
    found: List[int] = []
    linked = True
    for place in range(at, len(part)):
        if part[place].kind == SIDE:
            if not linked:
                break
            found.append(place)
            linked = False
        elif part[place].kind == "and":
            linked = True
    return found


def _refused(part: Sequence[_Mark]) -> Optional[Set[int]]:
    """Места способов, от которых в части отказались; ``None`` — не понять, от какого («вживую не надо готовые»)."""
    sides = [at for at, mark in enumerate(part) if mark.kind == SIDE]
    out: Set[int] = set()
    for at, mark in enumerate(part):
        if mark.kind in ("not", "without", "enough"):
            out.update(_ahead(part, at + 1) or [side for side in sides if side < at])
        elif mark.kind == "tired":
            if any(side < at for side in sides) and any(side > at for side in sides):
                return None
            out.update(sides)
    return out


def _settled(asked: FrozenSet[str], refused: FrozenSet[str], either: bool) -> str:
    """Способ из названных и отвергнутых: оба названы — вперемешку («или» — не понять), отвергнут один — другой,
    «не чередуй» — готовые, как обычно; не понять — «»."""
    if asked & refused:
        return ""
    if kn.RENDER_MIX in asked:
        return kn.RENDER_MIX
    if _BOTH <= asked and either:
        return ""
    if _BOTH <= asked:
        return kn.RENDER_READY if kn.RENDER_MIX in refused else kn.RENDER_MIX
    if asked:
        return min(asked)
    left = _BOTH - refused
    if refused == {kn.RENDER_MIX}:
        return kn.RENDER_READY
    return min(left) if len(left) == 1 else ""


def _mode(island: Sequence[_Mark]) -> str:
    asked: Set[str] = set()
    refused: Set[str] = set()
    for part in _parts(island):
        places = _refused(part)
        if places is None:
            return ""
        refused |= {part[at].side for at in places}
        asked |= {mark.side for at, mark in enumerate(part) if mark.kind == SIDE and at not in places}
    return _settled(frozenset(asked), frozenset(refused), any(mark.kind == "either" for mark in island))


# ── Способ → просьба и путь хода ──────────────────────────────────────────────────────────────────────────────

def _kinds(marks: Sequence[_Mark]) -> FrozenSet[str]:
    """Виды слов куска, в том числе внутри составных записей: «живой режим» — ещё и «режим», «весь сет» — и «сет»."""
    inner = {_LEXICON[(word,)].kind for mark in marks if len(mark.words) > 1 and mark.kind in (SIDE, "next")
             for word in mark.words if (word,) in _LEXICON}
    return frozenset({mark.kind for mark in marks} | (inner & {"regime", "set"}))


def _reading(mode: str, island: Sequence[_Mark], alone: bool) -> _Reading:
    kinds = _kinds(island)
    ordered = "order" in kinds
    lasting = mode == kn.RENDER_MIX or bool(kinds & _LASTING) or ("evening" in kinds and not ordered)
    wide = not ordered and (bool(kinds & {"evening", "regime"}) or (alone and "total" in kinds))
    sides = [mark for mark in island if mark.kind == SIDE]
    sure = any(mark.firm for mark in sides) or _BOTH <= _sides(sides)
    return _Reading(RenderAsk(mode, lasting, wide, alone), kinds, sure, any(mark.many for mark in sides))


def _read(text: str) -> Optional[_Reading]:
    """Первый кусок реплики, где способ понятен; вопрос и реплика не о способе — ``None``."""
    marks = _marks(text)
    if _question(text, marks):
        return None
    alone = all(mark.kind != OTHER for mark in marks)
    for piece in _pieces(marks, alone):
        mode = _mode(piece)
        if mode:
            return _reading(mode, piece, alone)
    return None


def _set_goes_on(reading: _Reading) -> bool:
    """Идёт сет, реплика меняет его способ. «Поставь сет вживую», «сыграй вживую» — новый заказ."""
    if "set" in reading.kinds:
        return reading.ask.lasting and "order" not in reading.kinds
    return reading.ask.lasting or "order" not in reading.kinds or reading.many


def _from_now_on(reading: _Reading) -> bool:
    """Сета нет, реплика меняет способ будущих заказов. «Играй вживую», «включи готовые» — просьба заиграть сейчас."""
    kinds = reading.kinds
    if kinds & {"set", "order"} or not reading.ask.lasting:
        return False
    if "switch" in kinds and "regime" not in kinds:
        return False
    if kinds & {"play", "together"} and not kinds & {"regime", "evening", "now"}:
        return False
    if "play" in kinds and not kinds & {"regime", "total"}:
        return False
    if reading.many and "next" in kinds:  # «дальше готовые»: надолго, а пьесы с таким названием нет
        return True
    return reading.sure or bool(kinds & {"switch", "play", "together", "back", "music", "enough", "tired"})


def render_ask(text: str) -> Optional[RenderAsk]:
    """Способ играть, названный в реплике («поставь сет вживую», «ты диджей, сегодня всё вживую»); не назван —
    ``None``."""
    reading = _read(text)
    return reading.ask if reading is not None else None


def blank_render(text: str) -> str:
    """Текст без слов о способе играть (на их месте пробелы той же длины): в «поставь сет про космос, чередуй живые и
    готовые» тема — космос. Способ не назван — текст как есть."""
    if _read(text) is None:
        return text or ""
    marks = _marks(text)
    said = [mark for piece in _pieces(marks, all(mark.kind != OTHER for mark in marks)) for mark in piece]
    out, spans = text, iter(phrase_spans(text))
    for about, run in groupby(said, lambda mark: mark.kind in _ABOUT_THE_WAY):
        words = list(run)
        places = [next(spans) for mark in words for _word in mark.words]
        if about and _sides(words):
            start, end = places[0][0], places[-1][1]
            out = out[:start] + " " * (end - start) + out[end:]
    return out


def render_route(text: str, in_set: bool) -> str:
    """Путь хода «способ играть» (``render:<способ>``) или «»: реплика вся о том, как играть дальше. ``in_set`` — идёт
    ли сет: под ним «вживую» — о нём, без него — просьба заиграть, её читает модель."""
    reading = _read(text)
    if reading is None or not reading.ask.alone:
        return ""
    if not (_set_goes_on(reading) if in_set else _from_now_on(reading)):
        return ""
    return f"{RENDER_ROUTE}:{reading.ask.mode}"


__all__ = ["RENDER_ROUTE", "RenderAsk", "blank_render", "render_ask", "render_route"]
