"""Песня звучит в своём размере (rob_box_project#3609): вальс — вальсом, 6/8 — на шесть восьмых.

До этого песня играла только 4/4: партитуры на 3/4, 6/8, 3/2, 9/8… — 36 % каталога (50 798 из 139 549) — не собирались
вовсе, а русские песни на 3/4 шли под бочку 4/4, и доли мелодии и ударных расходились с первого же такта.

Проверяются события готовой программы (``render.events``) — то, что услышит scsynth, — а не поля модели.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

import pytest

from rob_box_music import knowledge as kn
from rob_box_music import material as mt
from rob_box_music import works
from rob_box_music.arrange import song, song_meter
from rob_box_music.arrange.song import SongMaterial, song_track
from rob_box_music.model import BEATS_PER_BAR, STEPS_PER_BAR, PitchEvent, validate
from rob_box_music.render.events import program_events
from rob_box_music.render.renardo import render
from test_harmony_material import synthetic

#: Ля минор на 3/4: такт «половинная — четверть», аккорд на такт.
BARS = ((69, 72), (71, 74), (72, 76), (74, 71), (69, 64))


def waltz(bars: int, **kw) -> SongMaterial:
    """Тема на 3/4: ``bars`` тактов, партии — как их отдаёт ``harmonize`` (``per_bar=3``: без рисунков ударных)."""
    lead = tuple(note for i in range(bars) for note in ((BARS[i % 5][0], 2.0), (BARS[i % 5][1], 1.0)))
    base = dict(melody_id="waltz", title="Вальс", bpm=120, root=9, mode="minor", lead=lead, bass=((45, 3.0),) * bars,
                pad=(((57, 60, 64), 3.0),) * bars, pad_sus=0.4, drums="", hats="", per_bar=3.0)
    return SongMaterial(**{**base, **kw})


def score(meter, bars: int, *, chords=None, bpm=120, sections=()) -> mt.ScoreMaterial:
    """Партитура до мажор размера ``meter``: нота на единицу такта, аккорд и бас — на такт."""
    bar, unit = mt.bar_beats(meter), 4 / meter[1]
    melody = tuple(PitchEvent((72, 76, 79, 77, 74, 71)[(i + k) % 6], i * bar + k * unit, unit, 2)
                   for i in range(bars) for k in range(meter[0]))
    spans = tuple(mt.ChordSpan(i * bar, bar, (0, 5, 7, 0)[i % 4], "maj") for i in range(bars))
    bass = tuple(PitchEvent(c.root_pc + 36, c.beat, unit, 2) for c in spans)
    return replace(synthetic((0,)), meter=meter, bpm=bpm, melody=melody, chords=spans if chords is None else chords,
                   bass=bass, sections=sections)


def heard(track):
    """Роль → что прозвучит за проход формы: ``[(доля, midi | None, долей звучит)]`` по порядку; второй голос ширины
    пэда (он расстроен и опаздывает на 15 мс) — та же нота, его нет."""
    validate(track)
    program = render(track, "A")
    _parsed, events = program_events(program.code, program.form_beats)
    roles = {slot: role for role, slot in program.slots.items()}
    out = defaultdict(list)
    for e in events:
        if not e.detune:
            out[roles[e.slot]].append((e.beat, None if e.midi is None else int(e.midi), e.sus_beats))
    return {role: sorted(set(notes), key=lambda n: (n[0], n[1] or 0)) for role, notes in out.items()}


def beats(notes):
    return sorted({beat for beat, _midi, _sus in notes})


# ── тема на 3/4: русская песня из каталога ─────────────────────────────────────────────────────────────────────

def test_waltz_theme_keeps_the_kick_on_one_and_the_hats_on_two_and_three():
    """Четыре такта на 3/4, три куплета. Бочка — на первую долю каждого такта вальса, хэты — на вторую и третью."""
    track = song_track(waltz(4), seed=1)
    sound = heard(track)
    assert [(s.name, s.bars) for s in track.form.sections] == [("verse", 3), ("verse2", 3), ("chorus", 3)]
    assert track.form.bar_beats == render(track, "A").bar_beats == 3.0
    assert beats(sound["kick"]) == [12 + 3 * i for i in range(8)], "ударные входят со второго куплета"
    assert beats(sound["hats"]) == [12 + 3 * i + k for i in range(8) for k in (1, 2)]
    assert "clap" not in sound, "у вальса нет сильной доли для клэпа"


def test_waltz_verse_starts_where_the_last_one_ended_even_inside_a_model_bar():
    """Пять тактов на 3/4 — 15 долей, не целое число тактов модели. Куплеты идут подряд, без паузы на добор до 4/4, и
    ударные входят ровно на первой доле куплета, а не раньше и не тактом позже."""
    track = song_track(waltz(5), seed=1)
    sound = heard(track)
    lead = sound["lead"]
    assert [n[0] for n in lead] == [t + k for t in range(0, 45, 3) for k in (0, 2)]
    assert [n[1] for n in lead] == [m for bar in BARS for m in bar] * 3
    assert beats(sound["kick"])[0] == 15.0 and beats(sound["kick"]) == [15 + 3 * i for i in range(10)]
    assert track.form.bars_total == 12, "45 долей: конец формы — ближайший такт модели, 48"


def test_waltz_chords_strike_on_two_and_three_and_leave_one_to_the_bass():
    sound = heard(song_track(waltz(4), seed=1))
    assert beats(sound["pad"]) == [3 * i + k for i in range(12) for k in (1, 2)]
    assert {n[2] for n in sound["pad"]} == {kn.SONG_STAB_SHARE}
    assert beats(sound["bass"]) == [3 * i for i in range(12)]


def test_theme_with_a_broken_bar_is_refused():
    with pytest.raises(ValueError, match="не целое число тактов"):
        song_track(waltz(4, lead=((69, 13.0),), bass=((45, 13.0),), pad=(((57, 60, 64), 13.0),)), seed=1)
    with pytest.raises(ValueError, match="не целое число четвертей"):
        song_track(waltz(4, per_bar=1.5), seed=1)


# ── партитура в размере автора ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("meter", [(3, 4), (6, 8), (3, 8), (9, 8), (12, 8), (3, 2), (6, 4), (5, 4), (7, 8), (4, 2)])
def test_every_meter_plays_the_author_notes_at_their_own_beats(meter):
    """Размер в 4/4 не переводится: ноты автора — на своих долях, темп его."""
    material = score(meter, 12)
    track = song.score_song(material, seed=1)
    lead = [(beat, midi, sus) for beat, midi, sus in heard(track)["lead"]]
    assert lead == [(e.beat, e.midi, e.dur_beats) for e in material.melody]
    assert track.bpm == 120
    assert works.meter_fit(f"{meter[0]}/{meter[1]}") == 1.0


#: Размер → единицы такта, где бьёт роль: счёт такта на слух.
STROKES = {
    (3, 4): {"kick": (0,), "hats": (1, 2)},
    (3, 8): {"kick": (0,), "hats": (1, 2)},
    (3, 2): {"kick": (0,), "hats": (1, 2)},
    (6, 8): {"kick": (0,), "clap": (3,), "hats": (0, 1, 2, 3, 4, 5)},
    (12, 8): {"kick": (0, 6), "clap": (3, 9), "hats": tuple(range(12))},
    (9, 8): {"kick": (0,), "hats": tuple(range(9))},
    (6, 4): {"kick": (0,), "clap": (3,), "hats": (0, 1, 2, 3, 4, 5)},
    (5, 4): {"kick": (0,), "hats": (1, 2, 3, 4)},
    (7, 8): {"kick": (0,), "hats": (1, 2, 3, 4, 5, 6)},
}


@pytest.mark.parametrize("meter", sorted(STROKES))
def test_drums_count_the_bar_of_the_piece(meter):
    bars, bar, unit = 7, mt.bar_beats(meter), 4 / meter[1]
    sound = heard(song.score_song(score(meter, bars), seed=1))  # один куплет — полный состав
    assert {role: beats(sound[role]) for role in ("kick", "clap", "hats") if role in sound} == {
        role: [i * bar + k * unit for i in range(bars) for k in units] for role, units in STROKES[meter].items()}


def test_compound_bar_breaks_the_chord_from_the_bottom_on_every_pulse():
    """6/8: ломаный аккорд восьмыми, с каждой доли счёта (три восьмых) — снова от нижнего голоса."""
    pad = heard(song.score_song(score((6, 8), 4), seed=1))["pad"]
    assert [n[0] for n in pad] == [0.5 * i for i in range(24)]
    first = [n[1] for n in pad[:6]]
    assert first[:3] == first[3:] == sorted(first[:3]) and len(set(first[:3])) == 3


def test_section_starts_drums_on_its_own_first_beat():
    """Секция партитуры с пятого такта 3/4 (доля 15) — посреди такта модели: полный состав входит ровно на ней."""
    sections = (mt.ScoreSection("A", 0, 5, "text"), mt.ScoreSection("B", 5, 6, "text"))
    sound = heard(song.score_song(score((3, 4), 11, sections=sections), seed=1))
    assert beats(sound["kick"]) == [15 + 3 * i for i in range(6)]
    assert beats(sound["hats"])[:2] == [1, 2], "хэты у первого куплета из двух есть"


def test_unit_shorter_than_a_sixteenth_is_refused():
    assert works.meter_fit("3/32") == 0.0
    with pytest.raises(ValueError, match="3/32"):
        song.score_song(replace(score((3, 16), 8), meter=(3, 32)), seed=1)


def test_four_four_song_is_the_same_program_as_before():
    """Размеры со счётом 4/4 берут прежний рисунок в такт модели, а не рисунок на всю форму."""
    track = song.score_song(score((4, 4), 16), seed=1)
    assert len(track.parts["kick"].grid.steps) == STEPS_PER_BAR and track.form.bar_beats == BEATS_PER_BAR
    assert [i for i, step in enumerate(track.parts["kick"].grid.steps) if step.on] == [0, 8]
    half = song.score_song(score((2, 4), 16), seed=1)
    assert half.form.bar_beats == BEATS_PER_BAR and half.form.bars_total == 8


# ── длина нот и аккордов ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("meter", [(4, 4), (3, 4)])
def test_chord_longer_than_a_bar_sounds_to_its_end(meter):
    """Аккорд автора на четыре такта замолкал с первой же тактовой чертой: в пьесах на 4/4 пэд молчал 28 % времени
    аккордов (замер на 3714 партитурах)."""
    bar = mt.bar_beats(meter)
    long_chords = (mt.ChordSpan(0.0, 4 * bar, 0, "maj"), mt.ChordSpan(4 * bar, 4 * bar, 5, "maj"))
    pad = heard(song.score_song(score(meter, 8, chords=long_chords), seed=1))["pad"]
    assert {int(beat // bar) for beat in beats(pad)} == set(range(8))


def test_tied_note_is_held_over_the_bar_line():
    material = score((4, 4), 4)
    tied = replace(material, melody=(*material.melody[:3], PitchEvent(77, 3.0, 5.0, 2), *material.melody[8:]))
    lead = heard(song.score_song(tied, seed=1))["lead"]
    assert next(sus for beat, _midi, sus in lead if beat == 3.0) == 5.0


def test_song_from_a_later_bar_keeps_the_chord_that_is_already_sounding():
    material = score((3, 4), 8, chords=(mt.ChordSpan(0.0, 12.0, 0, "maj"), mt.ChordSpan(12.0, 12.0, 7, "maj")))
    chords = song.from_bar(material, 2).chords
    assert [(c.beat, c.dur_beats, c.root_pc) for c in chords] == [(0.0, 6.0, 0), (6.0, 12.0, 7)]


# ── темп без метронома и предел длины ──────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("meter, bpm", [((4, 4), 100), ((3, 4), 100), ((6, 8), 120), ((3, 2), 176), ((3, 8), 82),
                                        ((6, 4), kn.BPM_RANGE[1])])
def test_tempo_without_a_mark_is_the_usual_one_for_the_meter(meter, bpm):
    assert song.score_song(score(meter, 8, bpm=None), seed=1).bpm == bpm
    assert song.score_song(score(meter, 8, bpm=90), seed=1).bpm == 90


def test_long_piece_is_cut_by_whole_verses():
    """Самая длинная песня — ``SONG_MAX_BARS`` тактов модели: лишние куплеты отпадают целиком, ноты за ними молчат."""
    material = score((3, 4), 400)
    track = song.score_song(material, seed=1)
    limit = kn.SONG_MAX_BARS * BEATS_PER_BAR
    end = max(beat + sus for beat, _midi, sus in heard(track)["lead"])
    assert end <= limit and end % (kn.SONG_SCORE_VERSE_BARS * 3) == 0
    with pytest.raises(ValueError, match="первый куплет длиннее"):
        song_meter.fitting([song_meter.Verse("A", 7, frozenset(), 0.0, limit + 3.0)])
