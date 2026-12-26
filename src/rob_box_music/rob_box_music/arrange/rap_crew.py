"""Рэп хором (rob_box_project#5542): куплет читает один, концы строк подхватывают все, а припев читают вместе.

Раскладку слогов даёт :func:`.rap.rap_flow`; с одним зерном она одна и та же у любого голоса, поэтому голоса встают слог в
слог и отличаются высотой, телом и парой сотых секунды. Под ними — битбокс и бас петли под рэп (:mod:`.beatbox`), на
припеве ещё и подпевки. На выходе тот же :class:`.choir.ChoirPlan`, что у хора.
"""

from __future__ import annotations

import json
from types import MappingProxyType
from typing import Dict, List, Mapping, NamedTuple, Sequence, Tuple

from .beatbox import GROOVES, PER_BAR, Stage, chosen_set, laid
from .choir import ChoirPlan, Clip, Voice, clip_of
from .choir_parts import STYLES, finished
from .rap import Flow, Items, rap_flow

#: Кто читает куплеты по очереди.
LEADERS: Tuple[str, ...] = ("male", "female", "child")


class Mate(NamedTuple):
    """Голос толпы: тело, насколько он крупнее или мельче (``Clip.tint``), сторона, громкость, дБ, и опоздание, секунд."""

    body: str
    tint: float
    pan: float
    level_db: float
    late_s: float


#: Кто подхватывает и насколько громко, дБ, читает ведущий. Замер 26.12 на полном миксе: толпа на равных с ведущим
#: съедает слова припева, а бит без уступки — и куплета.
CREW: Tuple[Mate, ...] = (Mate("male", 1.3, -0.6, -8.0, 0.012), Mate("female", 0.0, 0.55, -9.0, 0.018),
                          Mate("child", 0.0, -0.25, -11.0, 0.024), Mate("male", -1.6, 0.35, -9.0, 0.006))
LEADER_DB = 5.0
#: Подхват — последнее слово строки, а короче стольких слогов — с предыдущим.
CATCH_SYLLABLES = 2
#: Кусок → что звучит под словами (:data:`.beatbox._LAYERS`): вступление ударами, потом с басом.
OPENING: Tuple[Stage, ...] = (("kit", 1), ("bass", 1))
VERSE, HOOK = "rap", "rap_pads"
#: Пока ведущий читает, битбокс и бас тише на столько дБ; в паузах — в полный голос.
UNDER: Mapping[str, float] = MappingProxyType({"kit": 10.0, "hats": 12.0, "bass": 10.0})


def crew_rap(verses: Sequence[Sequence[Items]], hook: Sequence[Items] = (), seed: int = 0,
             style: str = "groove") -> ChoirPlan:
    """Рэп хором: куплеты ``verses`` — строки слогами движка — и припев ``hook`` после каждого. Припева нет — последние
    две строки последнего куплета повторяют все вместе."""
    if not verses:
        raise ValueError("рэпу нужен хотя бы один куплет")
    bar_s = PER_BAR * 60.0 / GROOVES[style].bpm
    refrain = hook or verses[-1][-2:]
    parts = [part for verse in verses for part in ((verse, False), (refrain, True))]
    if not hook:
        parts = [(verse, False) for verse in verses] + [(refrain, True)]
    rows: List[Stage] = list(OPENING)
    voices: List[Voice] = []
    turn = 0
    for lines, together in parts:
        flows = {body: rap_flow(lines, bar_s, body, seed + len(rows)) for body in {*LEADERS, *(mate.body for mate in CREW)}}
        first = sum(bars for _kind, bars in rows)
        leader = LEADERS[0 if together else turn % len(LEADERS)]
        voices += _told(flows, leader, first, together)
        turn += not together
        rows.append((HOOK if together else VERSE, flows[leader].bars))
    bars = sum(count for _kind, count in rows)
    chosen = chosen_set(style, seed, bars)
    backing, beats, levels = laid(chosen, rows)
    plan = finished(chosen.song, bars, [*backing, *voices], beats, levels, STYLES["band"])
    return ChoirPlan(plan.song, plan.bars, plan.voices, plan.beats, plan.beat_levels, tuple(UNDER.items()))


def _told(flows: Dict[str, Flow], leader: str, first: int, together: bool) -> List[Voice]:
    """Куплет с такта ``first``: ведущий и толпа — на концах строк, а ``together`` — на всей строке."""
    beat_s = 60.0 / flows[leader].bpm
    out: List[Voice] = []
    for index, (at, clip) in enumerate(flows[leader].lines):
        start = first * PER_BAR + at
        out.append(Voice(f"mc{first}_{index}", clip, start, "lead", LEADER_DB, 0.0, 0.06))
        cut = 0 if together else catch(clip)
        for number, mate in enumerate(CREW):
            notes = flows[mate.body].lines[index][1].notes[cut:]
            origin = notes[0][1]
            shout = clip_of(mate.body, notes, origin, vibrato=0.0, tint=mate.tint)
            out.append(Voice(f"crew{number}_{first}_{index}", shout, start + origin + mate.late_s / beat_s, "voices",
                             mate.level_db, mate.pan, 0.12))
    return out


def catch(clip: Clip) -> int:
    """С какой ноты строку подхватывают: начало последнего слова, а оно короткое — начало слова перед ним."""
    ends = [bool(json.loads(sound.raw).get("wordEnd")) for _midi, _at, _beats, sound in clip.notes]
    starts = [0, *(index + 1 for index, end in enumerate(ends[:-1]) if end)]
    return next((start for start in reversed(starts) if len(ends) - start >= CATCH_SYLLABLES), 0)


__all__ = ["CREW", "LEADERS", "Mate", "catch", "crew_rap"]
