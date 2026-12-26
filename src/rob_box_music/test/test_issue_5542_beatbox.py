"""rob_box_project#5542: битбокс — номер слоями и петля под рэп. Ноты и удары проверяются по плану, звук — у робота."""

from __future__ import annotations

from collections import Counter

import pytest

from rob_box_music.arrange import beatbox as bb
from rob_box_music.arrange.choir import BASS_RANGE
from rob_box_music.render.chimera import plan_jobs

STYLES = sorted(bb.GROOVES)
#: Знаки, которые умеет движок (``render beatbox``).
SIGNS = {"B", "t", "tss", "Pf", "K", "^K", "!", "P!", "kch", "m"}
MINOR = {0, 2, 3, 5, 7, 8, 10}


def plan_seconds(plan) -> float:
    """Сколько звучит номер с последним выкриком: он занимает такт после номера."""
    return (plan.bars + 1) * bb.PER_BAR * 60.0 / plan.song.bpm


def sounding(plan, first: int, bars: int) -> set:
    """Какие голоса звучат в тактах: имена без номера такта."""
    start, end = first * bb.PER_BAR, (first + bars) * bb.PER_BAR
    return {voice.name.rstrip("0123456789") for voice in plan.voices
            if any(start <= voice.at + note[1] < end for note in voice.clip.notes)}


# ── номер ───────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("style", STYLES)
def test_the_number_grows_layer_by_layer(style):
    """Удары → тарелочки → бас → подпевки → сбивка без голосов → всё сразу и рифф."""
    plan = bb.routine(style)
    first, heard = 0, []
    for kind, bars in bb.stages(style):
        hats = any(beat.kind == "hats" and first <= beat.bar < first + bars for beat in plan.beats)
        heard.append((kind, sounding(plan, first, bars), hats))
        first += bars
    layers = {kind: (voices, hats) for kind, voices, hats in heard}
    assert [kind for kind, _voices, _hats in heard][:6] == ["kit", "hats", "bass", "pads", "solo", "full"]
    assert layers["kit"] == (set(), False) and layers["hats"] == (set(), True)
    assert layers["bass"] == ({"bass"}, True)
    assert layers["pads"] == ({"bass", "pad_female", "pad_male"}, True)
    assert layers["solo"] == (set(), False)
    assert {"bass", "pad_female", "pad_male", "riff", "top", "hey_female", "hey_child"} <= layers["full"][0]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("seconds", [15, 25, 40, 60, 120, 180])
def test_the_number_lasts_as_long_as_asked(style, seconds):
    """Срок закладывается в куски, а не отрезается: промах — не больше половины продолжения, около 12 секунд."""
    plan = bb.routine(style, seconds)
    assert abs(plan_seconds(plan) - seconds) < 13.0
    assert sum(bars for _kind, bars in bb.stages(style, seconds)) == plan.bars
    assert bb.stages(style, seconds)[-1][0] == "full"  # номер кончается всем сразу


def test_every_seed_has_its_own_number_and_repeats_it():
    plans = [bb.routine("groove", seed=seed) for seed in range(12)]
    assert bb.routine("groove", seed=3) == plans[3]
    assert len({(plan.voices, plan.beats) for plan in plans}) > 6


def test_a_long_number_changes_the_riff_and_the_break():
    """Через сбивку — другой рифф и другие удары: две минуты одного и того же слушать незачем."""
    plan = bb.routine("groove", 120)
    riffs = [voice.clip for voice in plan.voices if voice.name.startswith("riff")]
    breaks, first = [], 0
    for kind, bars in bb.stages("groove", 120):
        if kind == "solo":
            breaks.append(tuple(beat.pattern for beat in plan.beats if first <= beat.bar < first + bars))
        first += bars
    assert len(set(riffs)) == len(bb.GROOVES["groove"].riffs)
    assert len(breaks) >= 3 and breaks[0] != breaks[1]


@pytest.mark.parametrize("style", STYLES)
def test_notes_stay_in_the_key_and_in_the_voices(style):
    for seed in range(8):
        plan = bb.routine(style, seed=seed)
        for voice in plan.voices:
            assert {(note[0] - plan.song.tonic) % 12 for note in voice.clip.notes} <= MINOR, voice.name
            if voice.group == "bass":
                assert all(BASS_RANGE[0] <= note[0] <= BASS_RANGE[1] for note in voice.clip.notes), voice.name


@pytest.mark.parametrize("style", STYLES)
def test_the_engine_sings_little_however_long_the_number(style):
    """Счёт на роботе — по разным записям: две минуты поются из тех же трёх десятков, что и сорок секунд."""
    short, long = (len(plan_jobs(bb.routine(style, seconds))) for seconds in (40, 180))
    assert short <= 30 and long <= 36


# ── удары ───────────────────────────────────────────────────────────────────────────────────────────────────────

def all_patterns():
    for groove in bb.GROOVES.values():
        yield from (*groove.kit, groove.hats)
    for pair in bb.SOLOS:
        yield from pair
    yield bb.FILL


@pytest.mark.parametrize("pattern", sorted(set(all_patterns())))
def test_patterns_are_sixteen_steps_the_engine_knows(pattern):
    groups = [group.split() for group in pattern.split("|")]
    assert [len(group) for group in groups] == [4, 4, 4, 4]
    assert {sign.rstrip(">") for group in groups for sign in group} <= SIGNS | {"."}


def test_the_kick_is_louder_than_the_engine_sings_it_and_the_snare_is_not():
    """У движка в самом низу малый громче бочки на 10 дБ: битбоксу нужно наоборот."""
    kick, snare = bb.hit_gains("B>")[0], bb.hit_gains("Pf>")[0]
    assert kick[0] - snare[0] >= 15 and kick[1] > snare[1]


def test_a_rest_keeps_the_level_of_the_last_hit_and_a_ghost_is_quieter():
    loud, tail, ghost, tail_of_ghost = bb.hit_gains("B> . B .")
    assert loud == tail and ghost == tail_of_ghost
    assert ghost == (loud[0] + bb.GHOST_DB, loud[1] + bb.GHOST_DB)


def test_every_beat_carries_the_level_of_its_steps():
    for beat in (*bb.routine("fast").beats, *bb.rap_loop().beats):
        if beat.bar < bb.routine("fast").bars and beat.gains:
            assert len(beat.gains) == beat.steps == len(beat.pattern.split())


# ── петля под рэп ───────────────────────────────────────────────────────────────────────────────────────────────

def test_the_loop_leaves_the_middle_to_the_words():
    """Ни риффа, ни выкриков, ни последнего аккорда: поверх читает робот."""
    plan = bb.rap_loop()
    assert plan.bars == bb.LOOP_BARS and Counter(voice.group for voice in plan.voices).keys() == {"bass", "voices"}
    assert {voice.name.rstrip("0123456789") for voice in plan.voices} == {"bass", "pad_female", "pad_male"}
    assert all(voice.level_db <= -13 for voice in plan.voices if voice.group == "voices")


def test_the_loop_ends_where_it_begins():
    """Ни одна нота не тянется дальше петли, а последний такт — дробь, которая ведёт в первый."""
    plan = bb.rap_loop(seed=5)
    end = plan.bars * bb.PER_BAR
    assert max(voice.at + note[1] + note[2] for voice in plan.voices for note in voice.clip.notes) <= end + 1e-6
    assert max(beat.bar for beat in plan.beats) == plan.bars - 1
    kit = [beat.pattern for beat in plan.beats if beat.kind == "kit"]
    assert kit[-1].endswith("Pf . Pf> Pf>") and kit[0].startswith("B>")


def test_the_loop_holds_a_line_of_rap_in_a_bar():
    """Строка рэпа робота звучит 1,4–2,45 с (замер 119 строк, 26.12): такт петли её вмещает с запасом
    ``rap_pauses.BAR_FILL``, и строка не занимает двух тактов с паузой."""
    bar_s = bb.PER_BAR * 60.0 / bb.rap_loop().song.bpm
    assert 2.45 <= bar_s * 0.92 < 2.8


def test_loops_differ_by_seed():
    plans = [bb.rap_loop(seed=seed) for seed in range(8)]
    assert len({(plan.song.tonic, plan.voices[0].clip) for plan in plans}) >= 3


def test_unknown_style_is_named():
    with pytest.raises(ValueError, match="groove"):
        bb.routine("польку")
    with pytest.raises(ValueError, match="groove"):
        bb.rap_loop("польку")
