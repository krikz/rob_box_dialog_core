"""Слова ходов со слоями (#6949 Ж5 шаг 3): «убери бас», «бас и барабаны убери, а мелодию верни», «оставь одни барабаны».

Закрытая грамматика (ADR-0148 п.2): слова — таблицы ``knowledge.LAYERS`` (слои) и ``knowledge.LAYER_SPEECH`` (глаголы,
«кроме», «без», «только», «не нужен»…), слово вне таблиц — чужое. Глагол и слой стоят порознь, а знаки STT ставит как
придётся, поэтому реплика читается по шагам:

* :func:`_marks` — слова реплики видами таблиц (длинная запись побеждает: «бас бочку» — бочка, а не бас);
* :func:`_parts` — части между знаками и словами-границами («а», «потом», «чтобы», «и» перед глаголом);
* :func:`_moves_of` — глаголы части и их дополнения: «убери бас верни барабаны», «бас убери барабаны оставь»;
* :func:`_gather` — перечисление без глагола — своему глаголу: «убери бас, барабаны», «всё, кроме бочки, убери»;
* :func:`_read` — что ход берёт, а чего не касается: «всё, кроме барабанов», «не бас, а барабаны»;
* :data:`_HEARD` — виды правки по глаголу: «оставь барабаны» одно — оставить только их, рядом с «убери бас» — не
  трогать.

Просят ли вообще про играющую музыку, решает ``track_edit``; что ход сделает с треком — ``layers``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from . import knowledge as kn

#: Виды меток сверх видов ``LAYER_SPEECH``: слой, чужое слово, конец предложения, знак внутри него, слово-граница.
LAYER, OTHER, END, COMMA, BREAK = "layer", "other", "end", "comma", "break"
_VERBS = frozenset({"out", "off", "back", "keep", "add", "play", "run"})
_BOUNDS = frozenset({END, COMMA, BREAK, "turn", "next", "wish"})
_WHOLE = frozenset({"all", "music"})
#: Из чего состоит перечисление без глагола: «и барабаны», «кроме бочки»; часть, открытая «а» после «не», — ещё и
#: «только»: «убери не всё, а только бас».
_LISTED = frozenset({LAYER, "and", "all", "but", "not", "spare"})
_INSTEAD = "instead"
#: Чем дополнение после глагола продолжает сказанное до него: «бас убери и барабаны», «всё убери кроме бочки».
_LINKS = frozenset({"and", "but", "without"})
_NEEDLESS = frozenset({"needless", "unasked"})

#: Вид правки и его место в речи.
_Kinds = List[Tuple[int, str]]


def _lexicon() -> Dict[Tuple[str, ...], Tuple[str, str]]:
    """Запись речи (слова подряд) → вид метки и ключ слоя."""
    out = {tuple(entry.split()): (kind, "") for kind, entries in kn.LAYER_SPEECH.items() for entry in entries}
    for name, layer in kn.LAYERS.items():
        out.update({tuple(entry.split()): (LAYER, name) for entry in layer.forms})
        out.update({(*link, *entry.split()): (LAYER, name)
                    for entry in layer.joined for link in (("с",), ("со",), ("вместе", "с"))})
    for word in (*kn.EDIT_TOPIC.address, *kn.EDIT_TOPIC.fillers, *kn.EDIT_TOPIC.lead_skip):
        out.setdefault((word,), ("spare", ""))
    for word in kn.SING_CLAUSE_BREAKS:
        out.setdefault((word,), (BREAK, ""))
    out.update({(sign,): (END, "") for sign in ".!?;"})
    out.update({(sign,): (COMMA, "") for sign in ",:—–"})
    return out


_LEXICON = _lexicon()
_LONGEST = max(len(entry) for entry in _LEXICON)


@dataclass(frozen=True)
class LayerWords:
    """Ходы реплики со слоями: ``kinds`` — место в речи и вид правки (``knowledge.TRACK_EDITS``), ``taken`` — места
    слов, которые ходы прочитали: таблице правок их не видно («убери бас» — не «убавь бас»)."""

    kinds: Tuple[Tuple[int, str], ...] = ()
    taken: FrozenSet[int] = frozenset()


@dataclass(frozen=True)
class _Mark:
    """Запись речи: вид, место первого слова, слова, ключ слоя."""

    kind: str
    at: int = -1
    words: Tuple[str, ...] = ()
    layer: str = ""

    def among(self, forms: str) -> bool:
        """Слово слоя — из его особых форм (``some``, ``tune``)."""
        return bool(self.layer) and " ".join(self.words) in getattr(kn.LAYERS[self.layer], forms)


def _names(marks: Iterable[_Mark]) -> bool:
    """Дополнение хода названо: слой, «всё» или музыка целиком."""
    return any(mark.kind == LAYER or mark.kind in _WHOLE for mark in marks)


def _first(marks: Iterable[_Mark]) -> str:
    """Вид первого неслужебного слова."""
    return next((mark.kind for mark in marks if mark.kind != "spare"), "")


@dataclass
class _Part:
    """Часть реплики между границами; ``opened`` — какими границами открыта, ``sentence`` — номер предложения."""

    sentence: int = 0
    opened: Set[str] = field(default_factory=set)
    marks: List[_Mark] = field(default_factory=list)

    @property
    def foreign(self) -> bool:
        """В части есть чужие слова."""
        return any(mark.kind == OTHER for mark in self.marks)

    @property
    def idle(self) -> bool:
        """Одни служебные слова: «Робот», «ну давай»."""
        return not _first(self.marks)

    @property
    def listing(self) -> bool:
        """Перечисление слоёв без глагола."""
        listed = _LISTED | {"only"} if _INSTEAD in self.opened else _LISTED
        return "wish" not in self.opened and _names(self.marks) and all(m.kind in listed for m in self.marks)


@dataclass
class _Move:
    """Глагол с дополнением (``verb`` — ``None``: слои без глагола, «только барабаны»). ``left`` — дополнение раньше
    глагола; ``dead`` — не ход: «не убирай», «убери со стола», рассказ."""

    part: _Part
    verb: Optional[_Mark]
    marks: List[_Mark]
    left: bool = False
    dead: bool = False

    @property
    def kind(self) -> str:
        return self.verb.kind if self.verb else ""


@dataclass(frozen=True)
class _Object:
    """Прочитанное дополнение хода: ``layers`` — слои, ``but`` — «кроме них», ``without`` — «без них», ``flags`` — виды
    прочих слов («всё», «только», «обратно»); ``left`` — слои, о которых говорит таблица правок («бас погромче»)."""

    layers: Tuple[_Mark, ...]
    but: Tuple[_Mark, ...]
    without: Tuple[_Mark, ...]
    flags: FrozenSet[str]
    left: FrozenSet[_Mark]

    @property
    def gone(self) -> Tuple[_Mark, ...]:
        return self.but + self.without

    @property
    def whole(self) -> bool:
        return bool(self.flags & _WHOLE)


@dataclass(frozen=True)
class _Talk:
    """Вся реплика для чтения одного хода: ``sweeps`` — остальное убирают («остальное убери»), ``removed`` — роли слоёв,
    которые убирают, ``alone`` — ход в реплике один, чужих слов нет."""

    sweeps: bool
    removed: FrozenSet[str]
    alone: bool


# ── Слова → части ─────────────────────────────────────────────────────────────────────────────────────────────

def _marks(tokens: Sequence[str]) -> List[_Mark]:
    out: List[_Mark] = []
    at = 0
    while at < len(tokens):
        sizes = range(min(_LONGEST, len(tokens) - at), 0, -1)
        words = next((w for w in (tuple(tokens[at:at + n]) for n in sizes) if w in _LEXICON), (tokens[at],))
        kind, layer = _LEXICON.get(words, (OTHER, ""))
        out.append(_Mark(kind, at, words, layer))
        at += len(words)
    return out


def _wished(marks: Sequence[_Mark], wish: bool) -> List[_Mark]:
    """«Играют», «были», «остались» — просьба только после «пусть», «чтобы»: «чтобы остались одни барабаны», «чтобы
    баса не было»; без них это рассказ, слова чужие."""
    out: List[_Mark] = []
    for mark in marks:
        kind = mark.kind
        if kind in ("be", "stay"):
            kind = {"be": "spare", "stay": "keep"}[kind] if wish else OTHER
            if wish and out and out[-1].kind == "not":
                out[-1], kind = replace(out[-1], kind="needless"), "spare"
        out.append(replace(mark, kind=kind))
    return out


def _bounded(marks: Sequence[_Mark]) -> List[_Mark]:
    """«И» перед глаголом — граница, а не перечисление: «убери бас, барабаны и верни мелодию»."""
    out: List[_Mark] = []
    verb = False
    for mark in reversed(marks):
        if verb and mark.kind == "and":
            mark = replace(mark, kind=COMMA)
        verb = mark.kind in _VERBS or (verb and mark.kind in ("spare", "not"))
        out.append(mark)
    return out[::-1]


def _parts(marks: Sequence[_Mark]) -> List[_Part]:
    """Части реплики. Граница после одних служебных слов части не открывает; «бас пусть играет» — одна часть."""
    parts = [_Part()]
    for mark in _bounded(marks):
        part, ends = parts[-1], mark.kind == END
        if mark.kind not in _BOUNDS:
            part.marks.append(mark)
        elif part.idle or (mark.kind == "wish" and part.listing):
            part.opened.add(mark.kind)
            part.sentence += ends
        else:
            parts.append(_Part(part.sentence + ends, {mark.kind}))
    parts = [part for part in parts if not part.idle]
    for part, before in zip(parts, [_Part(), *parts]):
        if "turn" in part.opened and any(mark.kind == "not" for mark in before.marks):
            part.opened.add(_INSTEAD)
        part.marks = _wished(part.marks, "wish" in part.opened)
    return parts


# ── Глаголы и их дополнения ───────────────────────────────────────────────────────────────────────────────────

def _head(gap: Sequence[_Mark], verb: str) -> List[_Mark]:
    """Дополнение после глагола — до чужого слова. «Мелодию из Титаника», «верни мелодию Титаника» — чужая мелодия."""
    end = next((k for k, mark in enumerate(gap) if mark.kind == OTHER), len(gap))
    own = list(gap[:end])
    linked = end < len(gap) and bool(own) and own[-1].kind == "of"
    if linked:
        own.pop()
    if own and own[-1].among("tune") and (linked or (end < len(gap) and verb == "back")):
        own.pop()
    return own


def _tail(gap: Sequence[_Mark]) -> List[_Mark]:
    """Дополнение перед глаголом — после последнего чужого слова."""
    return list(gap[max((k + 1 for k, mark in enumerate(gap) if mark.kind == OTHER), default=0):])


def _handed(marks: List[_Mark]) -> List[_Mark]:
    """Последнее названное у прежнего глагола — глаголу без дополнения: «убери бас и барабаны оставь», «оставь барабаны
    остальное убери». Названное у прежнего глагола одно — оно его."""
    at = max((k for k, mark in enumerate(marks) if _names([mark])), default=0)
    if not _names(marks[:at]):
        return []
    at -= marks[at - 1].kind == "only"
    given = marks[at:]
    del marks[at:]
    return given


def _asked(part: _Part, at: int) -> bool:
    """Глагол на месте ``at`` части — просьба. Запрет — «не» прямо перед ним («не убирай»; «не убери» — оговорка STT);
    инфинитив — просьба, пока до него нет «не надо» и чужих слов («Петя хочет убрать бас»)."""
    before, word = part.marks[:at], part.marks[at].words[0]
    if _first(reversed(before)) == "not" and word not in kn.EDIT_NEGATION_SLIP_VERBS:
        return False
    return not (word.endswith("ть") and any(mark.kind == OTHER or mark.kind in _NEEDLESS for mark in before))


def _moves_of(part: _Part) -> List[_Move]:
    """Ходы части. Глаголов несколько — дополнения либо все перед ними («бас убери барабаны оставь»), либо все после."""
    marks = part.marks
    places = [k for k, mark in enumerate(marks) if mark.kind in _VERBS]
    if not places:
        return [_Move(part, None, list(marks), left=marks[0].kind == LAYER, dead=part.foreign)]
    gaps = [marks[a + 1:b] for a, b in zip([-1, *places], [*places, len(marks)])]
    before = len(places) > 1 and _names(gaps[0]) and not _names(gaps[-1])
    moves: List[_Move] = []
    for k, at in enumerate(places):
        right = _head(gaps[k + 1], marks[at].kind) if at == places[-1] or not before else []
        left = _tail(gaps[k]) if k == 0 or before else []
        if moves and not _names([*left, *right]):
            left = _handed(moves[-1].marks)
        moves.append(_move(part, at, left, right))
    return moves


def _move(part: _Part, at: int, left: List[_Mark], right: List[_Mark]) -> _Move:
    """Ход глагола на месте ``at`` части. Дополнение — сказанное после него (``right``); сказанное раньше (``left``) —
    когда после ничего не названо или названное его продолжает: «бас убери и барабаны»."""
    verb = part.marks[at]
    reach = left if not _names(right) or _first(right) in _LINKS else []
    alien = part.foreign and (verb.kind in ("play", "run") or not _names([*reach, *right]))
    return _Move(part, verb, [*reach, *right], _names(reach), alien or not _asked(part, at))


# ── Перечисления без глагола ──────────────────────────────────────────────────────────────────────────────────

def _row(parts: Sequence[_Part], at: int, step: int) -> List[int]:
    """Места перечислений, что стоят подряд рядом с частью ``at`` (``step`` — в какую сторону); «а» ряд обрывает."""
    out = []
    k = at + step
    while 0 <= k < len(parts) and parts[k].listing and parts[k].sentence == parts[at].sentence:
        if "turn" in parts[max(k, k - step)].opened:
            break
        out.append(k)
        k += step
    return sorted(out)


def _around(parts: Sequence[_Part], said: Sequence[List[_Move]], at: int) -> Tuple[Optional[_Move], Optional[_Move]]:
    """Ходы рядом с перечислением ``at``: последний до него и первый после него в том же предложении."""
    past = [move for moves in said[:at] for move in moves]
    later = (move for moves in said[at + 1:] for move in moves if move.part.sentence == parts[at].sentence)
    return (past[-1] if past else None), next(later, None)


def _says(move: Optional[_Move], kinds: Iterable[str]) -> bool:
    """В дополнении хода есть слово одного из видов ``kinds``."""
    return move is not None and any(mark.kind in kinds for mark in move.marks)


def _host(parts: Sequence[_Part], said: Sequence[List[_Move]], at: int) -> Optional[_Move]:
    """Ход, чьё дополнение продолжает перечисление ``at``: «кроме бочки» — прошлый ход или следующий про «всё», «а
    барабаны» — «убери не бас», «. И барабаны» — прошлое предложение, прочее — глагол раньше в предложении, иначе позже
    («бас, барабаны убери»)."""
    part, (last, later) = parts[at], _around(parts, said, at)
    near = last is not None and last.part.sentence == part.sentence
    if _first(part.marks) == "but":
        return last if _says(last, {LAYER, *_WHOLE}) else (later if _says(later, _WHOLE) else None)
    if "turn" in part.opened:
        return last if near and _says(last, {"not"}) else None
    if near or (last is not None and _first(part.marks) == "and"):
        return last
    return later if later is not None and later.left else None


def _join(move: _Move, parts: Sequence[_Part], rows: Sequence[int], at: int) -> None:
    """Перечисления ``rows`` — в дополнение хода части ``at``, по порядку речи."""
    for k in reversed([k for k in rows if k < at]):
        move.marks[:0] = [*parts[k].marks, _Mark(COMMA)]
    for k in (k for k in rows if k > at):
        move.marks += [_Mark("turn" if "turn" in parts[k].opened else COMMA), *parts[k].marks]


def _own_rows(move: _Move, parts: Sequence[_Part], at: int, free: Set[int]) -> List[int]:
    """Перечисления глагола без дополнения из части ``at``: что стоят перед ним, а нет таких — после него («бас,
    барабаны — убери», «убери: бас, барабаны»). ``free`` — ещё ничьи."""
    if move.dead or _names(move.marks):
        return []
    rows = [n for step in (-1, 1) for n in _row(parts, at, step) if n in free]
    return [n for n in rows if n < at] or rows


def _gather(parts: Sequence[_Part]) -> List[_Move]:
    """Ходы реплики по порядку; перечисления отданы своим ходам: сначала — глаголу без дополнения (:func:`_own_rows`),
    потом — по :func:`_host`."""
    said = [[] if part.listing else _moves_of(part) for part in parts]
    free = {k for k, part in enumerate(parts) if part.listing}
    places = [(k, move) for k, moves in enumerate(said) for move in moves]
    for k, move in places:
        rows = _own_rows(move, parts, k, free)
        _join(move, parts, rows, k)
        free -= set(rows)
    for n in sorted(free):
        host = _host(parts, said, n)
        for k in (k for k, move in places if move is host):
            _join(host, parts, [n], k)
    return [move for _k, move in places]


# ── Дополнение хода ───────────────────────────────────────────────────────────────────────────────────────────

def _loud(move: _Move) -> Set[_Mark]:
    """Слои, чью громкость называют: слово громкости рядом («бас чуть погромче», «погромче бас», «громкость баса»)."""
    marks = [mark for mark in move.marks if mark.kind not in ("spare", "degree")]
    out = set()
    for k, mark in enumerate(marks):
        if mark.kind != "loud":
            continue
        near = [m for m in (*marks[max(k - 1, 0):k], *marks[k + 1:k + 2]) if m.kind == LAYER]
        out.update(near[:1] if move.left else near[-1:])
    return out


def _for_table(move: _Move, layers: Sequence[_Mark], flags: Set[str]) -> FrozenSet[_Mark]:
    """Слои, о которых говорит таблица правок, а не ход: «бас погромче», «убери немного баса», «добавь баса»."""
    out = _loud(move)
    if (move.kind == "keep" and out) or (move.kind in ("out", "off") and "degree" in flags):
        return frozenset(layers)
    if move.kind in ("out", "off"):
        out |= {mark for mark in layers if mark.among("some")}
    if move.kind == "add" and "backward" not in flags:
        out |= {mark for mark in layers if mark.layer == "bass"}
    return frozenset(out)


def _read(move: _Move) -> _Object:
    """Что ход берёт: слои по сторонам «кроме», «без» и «не» («а» после «не бас» возвращает к своим) и прочие слова.
    Слой после предлога («под барабаны») и «эта мелодия» — не слои трека."""
    sides: Dict[str, List[_Mark]] = {"": [], "but": [], "without": [], "not": []}
    side, flags = "", set()
    following = [*move.marks[1:], _Mark("")]
    for previous, mark, after in zip([_Mark(""), *move.marks], move.marks, following):
        if mark.kind in sides:
            side = mark.kind
        elif mark.kind == "turn":
            side = "" if side == "not" else side
        elif mark.kind == LAYER:
            if previous.kind != "of" and not (previous.kind == "pointer" and mark.among("tune")):
                sides[side].append(mark)
        elif side != "not" and not (mark.kind == "all" and after.kind == LAYER):
            flags.add(mark.kind)
    left = _for_table(move, sides[""], flags)
    layers = tuple(mark for mark in sides[""] if move.kind == "back" or mark not in left)
    return _Object(layers, tuple(sides["but"]), tuple(sides["without"]), frozenset(flags), left)


# ── Виды правки по глаголу ────────────────────────────────────────────────────────────────────────────────────

def _named(move: str, layers: Iterable[_Mark]) -> _Kinds:
    return [(mark.at, kn.LAYER_MOVES[move].kind.format(layer=mark.layer)) for mark in layers]


def _inside(layers: Iterable[_Mark], talk: _Talk) -> List[_Mark]:
    """Слои — часть того, что убирают: бочка при «убери барабаны»."""
    return [mark for mark in layers if set(kn.LAYERS[mark.layer].roles) < talk.removed]


def _all_back(move: _Move) -> _Kinds:
    return [(next(mark.at for mark in (move.verb, *move.marks) if mark and mark.at >= 0), kn.LAYER_ALL_BACK.kind)]


def _heard_out(move: _Move, obj: _Object, talk: _Talk) -> _Kinds:
    """«Убери бас», «убери всё, кроме барабанов», «убери барабаны, кроме бочки». «Убери всё» — не ход; «выключи мелодию»
    — выключить музыку."""
    if obj.whole and obj.but:
        return _named("only", obj.but)
    if move.kind == "off" and talk.alone and all(mark.among("tune") for mark in obj.layers):
        return []
    return _named("out", obj.layers) + _named("back", _inside(obj.but, talk))


def _heard_back(move: _Move, obj: _Object, talk: _Talk) -> _Kinds:
    """«Верни бас», «верни всё, кроме баса», «верни как было». После «убери всё» вернуть барабаны — оставить их одни."""
    if obj.layers:
        return _named("only" if talk.sweeps else "back", obj.layers) + _named("out", obj.gone)
    if "all" in obj.flags or ("backward" in obj.flags and talk.alone):
        return _all_back(move) + _named("out", obj.gone)
    return []


def _heard_keep(_move: _Move, obj: _Object, talk: _Talk) -> _Kinds:
    """«Оставь одни барабаны», «оставь всё, кроме баса». Без «только» и «остальное убери» слой не один: «убери бас,
    барабаны оставь» — барабаны не трогать, «убери барабаны, оставь бочку» — бочка из барабанов возвращается."""
    if obj.whole:
        return _named("out", obj.gone)
    if "only" in obj.flags or talk.sweeps or talk.alone:
        return _named("only", obj.layers) + _named("out", obj.gone)
    return _named("back", _inside(obj.layers, talk)) + _named("out", obj.gone)


def _heard_add(_move: _Move, obj: _Object, _talk: _Talk) -> _Kinds:
    """«Добавь барабаны» — вернуть; «добавь мелодию» без «обратно» — заказ, «добавь баса» — таблица правок."""
    return _named("back", [mark for mark in obj.layers if "backward" in obj.flags or not mark.among("tune")])


def _heard_run(move: _Move, obj: _Object, _talk: _Talk) -> _Kinds:
    """«Играй только барабаны», «играй без баса», «играй всё, кроме баса», «продолжай снова с басом»."""
    if "music" in obj.flags:
        return []
    if "only" in obj.flags:
        return _named("only", obj.layers) + _named("out", obj.gone)
    if "backward" not in obj.flags:
        return _named("out", obj.gone)
    whole = _all_back(move) if obj.whole else []
    return whole + _named("back", obj.layers) + _named("out", obj.gone)


def _heard_play(move: _Move, obj: _Object, talk: _Talk) -> _Kinds:
    """«Включи барабаны» — вернуть, «дай бас» — добавить баса; «включи мелодию» без «обратно» — заказ."""
    kinds = _heard_run(move, obj, talk)
    if obj.flags & {"music", "only", "backward"}:
        return kinds
    bass = [(mark.at, "more_bass") for mark in obj.layers if mark.layer == "bass"]
    rest = [mark for mark in obj.layers if mark.layer != "bass" and not mark.among("tune")]
    return bass + _named("back", rest) + kinds


def _heard_bare(move: _Move, obj: _Object, talk: _Talk) -> _Kinds:
    """Слои без глагола: «только барабаны», «без баса», «баса не надо», «бас обратно», «пусть бас играет». «Убери бас,
    барабаны не надо» — их не трогать."""
    if obj.flags & _NEEDLESS:
        return [] if "unasked" in obj.flags and talk.removed else _named("out", obj.layers)
    kinds = _heard_run(move, obj, talk)
    wished = "wish" in move.part.opened and not obj.flags & {"music", "only", "backward"}
    return kinds + (_named("back", obj.layers) if wished else [])


_HEARD: Mapping[str, Callable[[_Move, _Object, _Talk], _Kinds]] = {
    "": _heard_bare, "out": _heard_out, "off": _heard_out, "back": _heard_back, "keep": _heard_keep,
    "add": _heard_add, "play": _heard_play, "run": _heard_run,
}


def _talk(parts: Sequence[_Part], read: Sequence[Tuple[_Move, _Object]]) -> _Talk:
    out = [obj for move, obj in read if move.kind in ("out", "off")]
    unwanted = out + [obj for move, obj in read if not move.verb and obj.flags & _NEEDLESS]
    return _Talk(
        any(obj.whole and not obj.layers and not obj.but for obj in unwanted),
        frozenset(role for obj in out for mark in obj.layers for role in kn.LAYERS[mark.layer].roles),
        len(read) == 1 and not any(part.foreign for part in parts),
    )


def _spoken(move: _Move, obj: _Object) -> Iterable[_Mark]:
    """Слова, что прочитал ход. Слово громкости и слой, о котором говорит таблица правок, — ей; с ними и глагол («убери
    баса и барабаны»)."""
    own = [mark for mark in move.marks if mark.kind not in ("loud", "degree") and mark not in obj.left]
    return own if obj.left or move.verb is None else [move.verb, *own]


def read_layers(tokens: Sequence[str]) -> LayerWords:
    """Ходы со слоями в реплике; ``tokens`` — слова (строчные, без «ё») и знаки по порядку (``source._phrase``). Слои
    без глагола и «играй без баса» после чужих слов — не ход, а заказ или рассказ: «сгенерируй песню, без барабанов».
    """
    parts = _parts(_marks(tokens))
    alien = next((part.marks[0].at for part in parts if part.foreign), len(tokens))
    moves = [move for move in _gather(parts) if not move.dead
             and (move.kind not in ("", "play", "run") or move.part.marks[0].at < alien)]
    read = [(move, _read(move)) for move in moves if _names(move.marks) or move.kind == "back"]
    talk = _talk(parts, read)
    kinds = [heard for move, obj in read for heard in _HEARD[move.kind](move, obj, talk)]
    if not kinds:
        return LayerWords()
    spoken = [mark for move, obj in read for mark in _spoken(move, obj)]
    taken = {at for mark in spoken for at in range(mark.at, mark.at + len(mark.words))}
    return LayerWords(tuple(sorted(dict.fromkeys(kinds))), frozenset(taken) - {-1})


__all__ = ["LayerWords", "read_layers"]
