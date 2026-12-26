"""Рэп голосом Химеры (rob_box_project#5542, шаг 4): слоги строк → доли, высота и длина.

Проверяется то, что слышно: ударный слог на доле, рифма вместе с малым, куплет не длиннее своих тактов, а строка,
которую не успеть, читается двумя.
"""

import json

import pytest
from test_issue_5542_new_song import engine

from rob_box_music.arrange import rap
from rob_box_music.arrange.rap import LONGEST, LONGEST_NOTE_S, PITCH, STEP, halves, line_beats, rap_flow
from rob_box_music.render.chimera import clip_job

VERSE = ("Я ро́бот Ро́бби, я чита́ю под би́т", "Колёса кру́тятся, мото́р не молчи́т",
         "Ка́мера смо́трит, микрофо́н не спи́т", "Ка́ждая стро́чка в та́кт звучи́т")
WIDE = "У́тро, ши́фу ва́рит ко́фе, на столе́ лежи́т лида́р"
BEATBOX_S, SYNTH_S = 240 / 90, 240 / 125  # такт петли битбокса и такт обычного бита


def _flow(lines=VERSE, bar_s=BEATBOX_S, **options):
    return rap_flow([engine(line) for line in lines], bar_s, **options)


def _syllables(flow):
    """(доля куплета, ударный ли слог, высота, длина в секундах) построчно."""
    return [[(at + note[1], json.loads(note[3].raw)["nucleus"]["stress"] == 1, note[0], note[2] * 60 / flow.bpm)
             for note in clip.notes] for at, clip in flow.lines]


@pytest.mark.parametrize("bar_s", [BEATBOX_S, SYNTH_S])
@pytest.mark.parametrize("seed", range(8))
def test_stresses_fall_on_beats_and_the_rhyme_on_the_snare(seed, bar_s):
    """Мутация: веса ``_WEIGHTS`` одинаковы — ударения уходят на слабые шестнадцатые."""
    flow = _flow(seed=seed, bar_s=bar_s)
    line = flow.beats / len(flow.lines)
    for index, row in enumerate(_syllables(flow)):
        rhyme = [at for at, stressed, _midi, _length in row if stressed][-1]
        assert rhyme == index * line + line - 1, (index, rhyme)  # последняя доля строки — слабая, там малый
        assert rhyme % 2 == 1
    stresses = [at for row in _syllables(flow) for at, stressed, _midi, _length in row if stressed]
    assert sum(at % 1 == 0 for at in stresses) >= 0.75 * len(stresses)


def test_a_line_takes_a_bar_of_the_beatbox_and_more_of_a_quick_beat():
    """90 ударов — такт на строку. На 125 в такт она вошла бы скороговоркой, а в два — растянулась бы напевом."""
    slow, quick = _flow(), _flow(bar_s=SYNTH_S)
    assert (slow.beats, slow.bars) == (16, 4)
    assert (quick.beats, quick.bars) == (24, 6)
    assert line_beats(8, SYNTH_S / 4) == 4 and line_beats(LONGEST, 240 / 170 / 4) == 8


def test_syllables_do_not_overlap_and_are_not_sung_out():
    for row in _syllables(_flow(seed=3)):
        for (at, stressed, _midi, length), following in zip(row, row[1:]):
            assert at + length / (60 / 90) <= following[0] + 1e-6
            assert length <= LONGEST_NOTE_S[not stressed] + 1e-6


def test_the_verse_enters_after_the_beat_and_leaves_silence_for_the_next_one():
    """Запись куплета начинается с такта: согласные перед гласным стоят до него, и на самой доле они бы пропали. За
    куплетом нужна тишина ``tail_s``: владелец речи отпускает реплику не сразу, и следующая опоздала бы на такт."""
    for seed in range(8):
        flow = _flow(seed=seed, tail_s=0.5)
        assert flow.lines[0][0] >= STEP
        assert flow.seconds - flow.ends_s >= 0.5 - 1e-6
    assert _flow().seconds == pytest.approx(4 * BEATBOX_S)


def test_a_last_syllable_that_does_not_fit_is_not_cut_to_a_click():
    flow = _flow([*VERSE[:3], "Зато́ у меня́ на столе́ лежи́т по́нчик"], tail_s=0.5)
    assert flow.lines[-1][1].notes[-1][2] * 60 / flow.bpm >= rap.SHORTEST_NOTE_S


def test_a_long_line_is_read_in_two_at_a_pause():
    parts = halves(engine(WIDE))
    assert [len(part) for part in parts] == [8, 8] or all(len(part) <= LONGEST for part in parts)
    assert parts[0][-1]["wordEnd"] and sum(map(len, parts)) == len(engine(WIDE))
    assert _flow((WIDE,)).beats == 8
    short = engine(VERSE[0])
    assert halves(short) == [short]


def test_the_voice_talks():
    """Ударный слог выше соседей и падает, рифма первой строки уходит вверх, второй — вниз."""
    flow = _flow()
    for index, (_at, clip) in enumerate(flow.lines):
        assert clip.vibrato == 0 and all(abs(note[0] - PITCH["male"]) < 7 for note in clip.notes)
        rhyme = json.loads(clip.notes[-1][3].raw)["pitch"][-1]
        assert rhyme["at"] == "end" and (rhyme["st"] > 0) == (index % 2 == 0)
    assert _flow(body="child").lines[0][1].body == "child"


def test_the_engine_gets_a_note_for_every_syllable():
    for _at, clip in _flow().lines:
        spec = json.loads(clip_job(clip, 90.0).spec)
        assert len(spec["syllables"]) == sum(midi > 0 for midi, _beats in spec["notes"]) == len(clip.notes)
        assert spec["syllables"][-1]["phraseEnd"] and spec["vibrato"] == 0


def test_the_same_seed_reads_the_same():
    assert _flow(seed=5) == _flow(seed=5) != _flow(seed=6)


@pytest.mark.parametrize("lines, bar_s", [([], BEATBOX_S), ([[]], BEATBOX_S), ([engine("раз два")], 0.0)])
def test_nothing_to_read(lines, bar_s):
    with pytest.raises(ValueError):
        rap_flow(lines, bar_s)
