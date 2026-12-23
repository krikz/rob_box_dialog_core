"""Слои играющего трека (#6949 Ж5 шаг 3): диджейские ходы «убери бас», «оставь одни барабаны», «верни всё».

Ход не пересочиняет трек: форма, партии и ноты те же, меняется только, какие роли слышно в каждой секции
(``model.Mix.heard``). Поэтому пульс, блэнд с соседним треком и своп баса считаются по форме, как и без хода:

* :class:`LayerCut` — что человек сделал со слоями: убрал, оставил одни, просил держать;
* :func:`plan_layers` — ходы реплики подряд (``knowledge.TRACK_EDITS`` группы ``layers``): что вышло, чего в треке нет,
  и отказ, когда осталась бы тишина;
* :func:`with_layers` — трек с этим ходом. «Оставь одни барабаны» в брейке, где барабанов по форме нет, — барабаны, а
  не тишина: рисунок оставленной роли продлевается кусками по ``knowledge.LAYER_HOLD_BARS`` тактов из ближайшей секции
  с теми же аккордами;
* :func:`enters_in` — через сколько тактов вернувшийся слой зазвучит: по форме он ещё может молчать.

Слова человека читает ``layer_words``, ставит ход на такт — движок робота.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import knowledge as kn
from .model import BEATS_PER_BAR, STEPS_PER_BAR, Grid, Part, PitchEvent, Step, Track, sounding

#: Подъёмы и удары на стыках ни в один слой не входят: убирает их только «оставь одни …».
_ACCENTS = frozenset({"fx"})
_HOLD = frozenset(kn.LAYER_HOLD_ROLES)
_PIECE_BEATS = kn.LAYER_HOLD_BARS * BEATS_PER_BAR
_PIECE_STEPS = kn.LAYER_HOLD_BARS * STEPS_PER_BAR


@dataclass(frozen=True)
class LayerCut:
    """Что человек сделал со слоями трека. ``muted`` — роли, которые убрал; ``solo`` — роли, кроме которых ничего не
    слышно (``None`` — такого хода не было); ``kept`` — роли, которые просил оставить: они звучат и там, где форма их
    не заказала. Пустой ход — трек как сочинён."""

    muted: FrozenSet[str] = frozenset()
    solo: Optional[FrozenSet[str]] = None
    kept: FrozenSet[str] = frozenset()

    def hears(self, role: str) -> bool:
        return role not in self.muted and (self.solo is None or role in self.solo)

    def audible(self, roles: Iterable[str]) -> FrozenSet[str]:
        return frozenset(role for role in roles if self.hears(role))

    def only(self, roles: FrozenSet[str]) -> "LayerCut":
        return LayerCut(self.muted - roles, roles, roles)

    def without(self, roles: FrozenSet[str]) -> "LayerCut":
        return LayerCut(self.muted | roles, None if self.solo is None else self.solo - roles, self.kept - roles)

    def back(self, roles: FrozenSet[str]) -> "LayerCut":
        return LayerCut(self.muted - roles, None if self.solo is None else self.solo | roles, self.kept)

    def settled(self, roles: Iterable[str]) -> "LayerCut":
        """Все слои трека снова слышно — ход снят: трек идёт как сочинён, подъёмы на стыках возвращаются с ним."""
        return self if set(roles) - _ACCENTS - self.audible(roles) else LayerCut()

    def describe(self) -> str:
        """Строка журнала; хода нет — «»."""
        out = [] if self.solo is None else ["только " + "+".join(sorted(self.solo))]
        return ", ".join(out + (["без " + "+".join(sorted(self.muted))] if self.muted else []))


def layer_roles(kind: str) -> FrozenSet[str]:
    """Роли слоя вида правки (``no_bass`` → бас); у «верни всё» — пусто."""
    layer = kn.TRACK_EDITS[kind].layer
    return frozenset(kn.LAYERS[layer].roles) if layer else frozenset()


@dataclass(frozen=True)
class LayerPlan:
    """Итог ходов реплики: ``cut`` — слои после них, виды правки по исходу (как в ``track_edit.EditPlan``). ``silent`` —
    остались бы одни подъёмы или тишина: ход не сделан, ``cut`` прежний."""

    cut: LayerCut
    applied: Tuple[str, ...] = ()
    limited: Tuple[str, ...] = ()
    missing: Tuple[str, ...] = ()
    silent: bool = False


def is_layer_move(kind: str) -> bool:
    return bool(kn.TRACK_EDITS[kind].move)


def _in_turn(kinds: Sequence[str]) -> List[Tuple[str, List[str]]]:
    """Ходы реплики в порядке исполнения: «верни всё» отменяет сказанное до него; дальше — что оставить (слои вместе:
    «только бас и барабаны»), что убрать, что вернуть."""
    every = kn.LAYER_ALL_BACK.kind
    start = max((i for i, kind in enumerate(kinds) if kind == every), default=-1)
    rest = [kind for kind in kinds[start + 1:] if is_layer_move(kind)]
    turns: List[Tuple[str, List[str]]] = [("all", [every])] if start >= 0 else []
    for move in ("only", "out", "back"):
        same = [kind for kind in rest if kn.TRACK_EDITS[kind].move == move]
        turns += [(move, same)] if move == "only" and same else [(move, [kind]) for kind in same if move != "only"]
    return turns


def _moved(cut: LayerCut, move: str, roles: FrozenSet[str]) -> LayerCut:
    if move == "all":
        return LayerCut()
    return {"only": cut.only, "out": cut.without, "back": cut.back}[move](roles)


def plan_layers(kinds: Sequence[str], roles: Iterable[str], cut: LayerCut) -> LayerPlan:
    """Что ходы ``kinds`` сделают со слоями трека из ролей ``roles``, где уже сделан ход ``cut``. Слоя нет в треке —
    ``missing``; слышно то же, что было, — ``limited``."""
    roles, was = frozenset(roles), cut
    out: Dict[str, List[str]] = {"applied": [], "limited": [], "missing": []}
    for move, same in _in_turn(kinds):
        known = [kind for kind in same if move == "all" or layer_roles(kind) & roles]
        out["missing"] += [kind for kind in same if kind not in known]
        if not known:
            continue
        after = _moved(cut, move, frozenset().union(*(layer_roles(kind) for kind in known)) & roles).settled(roles)
        changed = after.audible(roles) != cut.audible(roles) or (after.solo is None) != (cut.solo is None)
        out["applied" if changed else "limited"] += known
        cut = after
    if not cut.audible(roles) & _HOLD and out["applied"]:
        return LayerPlan(was, missing=tuple(out["missing"]), silent=True)
    return LayerPlan(cut, *(tuple(out[name]) for name in ("applied", "limited", "missing")))


# ── Рисунок слоя: где звучит и чем продлён ────────────────────────────────────────────────────────────────────

def _holds(track: Track) -> bool:
    """Рисунок можно продлить куском: клубная форма из секций, кратных куску (у песни куплет — вся мелодия)."""
    return not track.form.song and all(sec.bars % kn.LAYER_HOLD_BARS == 0 for sec in track.form.sections)


def _free_of_blend(track: Track, i: int) -> bool:
    """Секция вне блэнда с соседним треком: вход и хвост. Там бочка и бас — по одному на две деки (своп баса)."""
    return i > 0 and not track.form.sections[i].name.startswith("outro")


def _wanted(track: Track, i: int, cut: LayerCut, audible: FrozenSet[str], blends: bool) -> FrozenSet[str]:
    """Роли секции ``i`` после хода: заказанные формой из слышимых; сверх них — те, что просили оставить, и все
    слышимые, если иначе в секции была бы тишина."""
    own = frozenset(track.form.sections[i].roles) & audible
    if blends and not _free_of_blend(track, i):
        return own
    return own | (cut.kept if own - _ACCENTS else audible) & audible & _HOLD


def with_layers(track: Track, cut: LayerCut, blends: bool = False) -> Track:
    """Трек с ходом ``cut``: форма и партии прежние, слышно только оставленное (``Mix.heard``). ``blends`` — трек сета:
    на входе и в хвосте, где его сводят с соседним, рисунок не продлевается."""
    roles = frozenset(track.parts)
    cut = cut.settled(roles)
    if cut == LayerCut():
        return track
    audible, sections = cut.audible(roles), track.form.sections
    wanted = [_wanted(track, i, cut, audible, blends) for i in range(len(sections))]
    held = {}
    for role in sorted(audible & _HOLD) if _holds(track) else ():
        added = [i for i, want in enumerate(wanted) if role in want and role not in sections[i].roles]
        part = _held(track, role, added)
        if part is not None:
            held[role] = part
    heard = tuple(frozenset(role for role in want if role in sec.roles or role in held)
                  for want, sec in zip(wanted, sections))
    return replace(track, parts={**track.parts, **held}, mix=replace(track.mix, heard=heard))


def _pieces(track: Track) -> List[int]:
    """Номер секции каждого куска формы (кусок — ``LAYER_HOLD_BARS`` тактов)."""
    return [i for i, sec in enumerate(track.form.sections) for _ in range(sec.bars // kn.LAYER_HOLD_BARS)]


def _chords(track: Track) -> List[Optional[Tuple[int, str]]]:
    """Объявленный аккорд каждого такта формы: ступень и качество; ``None`` — не объявлен."""
    out: List[Optional[Tuple[int, str]]] = []
    for sec in track.form.sections:
        chords = [(c.degree, c.quality) for c in track.harmony.progression.get(sec.name, ())[:sec.bars]]
        out += chords + [None] * (sec.bars - len(chords))
    return out


def _source(chords: Sequence[Optional[Tuple[int, str]]], sources: Sequence[int], piece: int) -> int:
    """Кусок, чей рисунок продлить в ``piece``: меньше тактов с чужим аккордом, дальше — та же половина восьмитакта,
    дальше — ближний."""
    size = kn.LAYER_HOLD_BARS

    def distance(source: int) -> Tuple[int, bool, int, int]:
        clash = sum(chords[piece * size + k] not in (None, chords[source * size + k]) for k in range(size))
        return clash, bool((source - piece) % 2), abs(source - piece), source

    return min(sources, key=distance)


def _held(track: Track, role: str, targets: Sequence[int]) -> Optional[Part]:
    """Партия роли с рисунком, продлённым в секции ``targets``; ``None`` — продлевать некуда или нечем."""
    part, pieces = track.parts[role], _pieces(track)
    empty = [k for k, i in enumerate(pieces) if i in targets]
    ordered = [k for k, i in enumerate(pieces) if role in track.form.sections[i].roles]
    if not empty:
        return None
    return _held_drum(part, ordered, empty, len(pieces)) if part.pitches is None else _held_notes(
        part, ordered, empty, _chords(track))


def _held_drum(part: Part, ordered: Sequence[int], empty: Sequence[int], total: int) -> Optional[Part]:
    """Ударная роль: сетка по кругу может уже заполнять нужные куски; иначе она развёрнута на форму, куски
    скопированы."""
    steps = part.grid.steps * (total * _PIECE_STEPS // len(part.grid.steps))
    grid: List[Tuple[Step, ...]] = [steps[k * _PIECE_STEPS:(k + 1) * _PIECE_STEPS] for k in range(total)]
    struck = [k for k in ordered if any(step.on for step in grid[k])]
    if not struck:
        return None
    silent = [k for k in empty if not any(step.on for step in grid[k])]
    if not silent:
        return part
    no_chords = [None] * (total * kn.LAYER_HOLD_BARS)
    copies = {k: grid[_source(no_chords, struck, k)] for k in silent}
    return replace(part, grid=Grid(tuple(step for k in range(total) for step in copies.get(k, grid[k]))))


def _held_notes(part: Part, ordered: Sequence[int], empty: Sequence[int],
                chords: Sequence[Optional[Tuple[int, str]]]) -> Optional[Part]:
    """Тональная роль: в пустой кусок скопированы ноты источника, хвост ноты обрезан концом куска."""
    notes: Dict[int, List[PitchEvent]] = {}
    for ev in part.pitches or ():
        notes.setdefault(int(ev.beat // _PIECE_BEATS), []).append(ev)
    sources = [k for k in ordered if k in notes]
    if not sources:
        return None
    added = []
    for piece in empty:
        source = _source(chords, sources, piece)
        shift, end = float((piece - source) * _PIECE_BEATS), float((piece + 1) * _PIECE_BEATS)
        added += [replace(ev, beat=ev.beat + shift, dur_beats=min(ev.dur_beats, end - ev.beat - shift))
                  for ev in notes[source]]
    return replace(part, pitches=tuple(sorted((*(part.pitches or ()), *added), key=lambda ev: ev.beat)))


def enters_in(track: Track, roles: FrozenSet[str], bar: int, loops: bool = False) -> Optional[int]:
    """Через сколько тактов после такта ``bar`` (0 — первый такт формы) зазвучит хоть одна из ``roles``: 0 — уже
    звучит, ``None`` — до конца формы не вступит. ``loops`` — форма идёт по кругу."""
    bars = [bool(roles & sounding(track, i)) for i, sec in enumerate(track.form.sections) for _ in range(sec.bars)]
    ahead = bars[bar:] + (bars[:bar] if loops else [])
    return ahead.index(True) if True in ahead else None


# ── Исход словами ─────────────────────────────────────────────────────────────────────────────────────────────

def _listed(names: Sequence[str]) -> str:
    """Слои перечислением: «бас», «бас и барабаны», «бас, барабаны и мелодия»."""
    return " и ".join(part for part in (", ".join(names[:-1]), *names[-1:]) if part)


def layer_phrases(kinds: Sequence[str], template: str) -> List[str]:
    """Фразы исхода ходов ``kinds`` — по одной на ход, слои вместе: «убрал бас и барабаны», «вернул мелодию».
    ``template`` — ``done`` или ``limit`` (``knowledge.LAYER_MOVES``)."""
    if kn.LAYER_ALL_BACK.kind in kinds:
        first = [getattr(kn.LAYER_ALL_BACK, template)]
    else:
        first = []
    moves: Dict[str, List[kn.Layer]] = {}
    for kind in kinds:
        edit = kn.TRACK_EDITS[kind]
        if edit.layer:
            moves.setdefault(edit.move, []).append(kn.LAYERS[edit.layer])
    return first + [getattr(kn.LAYER_MOVES[move], template).format(**_names(layers)) for move, layers in moves.items()]


def _names(layers: Sequence[kn.Layer]) -> Mapping[str, str]:
    return {"whom": _listed([layer.whom for layer in layers]), "of": _listed([layer.of for layer in layers])}


def missing_phrase(kinds: Sequence[str]) -> str:
    """«Мелодии в этом треке нет»; всё на месте — «»."""
    return kn.LAYER_MISSING.format(**_names([kn.LAYERS[kn.TRACK_EDITS[k].layer] for k in kinds])) if kinds else ""


def _bars_text(bars: int) -> str:
    """«1 такт», «2 такта», «8 тактов»."""
    tens, ones = bars % 100, bars % 10
    if ones == 1 and tens != 11:
        return f"{bars} такт"
    return f"{bars} такта" if 2 <= ones <= 4 and not 12 <= tens <= 14 else f"{bars} тактов"


def enters_phrase(bars: Optional[int]) -> str:
    """Когда вернувшийся слой зазвучит (:func:`enters_in`): сейчас — «», через N тактов, до конца трека — никогда."""
    if bars is None:
        return kn.LAYER_ENTERS_NEVER
    return kn.LAYER_ENTERS.format(bars=_bars_text(bars)) if bars else ""


__all__ = [
    "LayerCut", "LayerPlan", "enters_in", "enters_phrase", "is_layer_move", "layer_phrases", "layer_roles",
    "missing_phrase", "plan_layers", "with_layers",
]
