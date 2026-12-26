"""``AudioTrack`` и ``render_audio`` (ADR-0158 §2.4, PR-2): трек кэша — программа одной деки."""

import os

import pytest

from rob_box_music import knowledge as kn
from rob_box_music.model import AudioTrack, TrackError
from rob_box_music.render.audio import render_audio
from rob_box_music.render.events import program_events
from rob_box_music.render.renardo import RenderError

WAV = os.path.abspath("music_library/abc/track.16k.wav")


def test_audio_track_is_a_file_with_positive_length():
    with pytest.raises(TrackError, match="path"):
        AudioTrack("t", "relative/track.wav", 10.0)
    with pytest.raises(TrackError, match="duration_s"):
        AudioTrack("t", WAV, 0.0)
    with pytest.raises(TrackError, match="passes"):
        AudioTrack("t", WAV, 10.0, passes=0)
    assert AudioTrack("t", WAV, 1.5).source == "generated"


def test_render_plays_the_whole_file_once_in_the_loop_slot():
    program = render_audio(AudioTrack("gen_1", WAV, 89.5), "B")
    slot = kn.DECK_SLOTS["B"][8]
    assert program.slots == {"audio": slot} and program.deck == "B"
    # 60 BPM: доля — секунда; форма — файл, округлённый вверх до такта (89.5 → 92)
    assert program.bpm == kn.AUDIO_DEFAULT_BPM and program.form_beats == 92.0
    assert (f"{slot} >> loop({WAV!r}, dur=92, sus=89.5, atk=0.02, rel=1, "
            "amp=var([1, 0], [92, 92], start=Clock.next_bar()), fdeck=2)") in program.code
    assert program.tail_beats == 0.0  # один проход: нота не звучит за границей формы
    assert program.sample_files == frozenset({WAV}) and not program.synths and not program.samples
    assert render_audio(AudioTrack("gen_1", WAV, 89.5), "B") == program  # детерминирована


def test_nominal_bpm_sets_the_deck_tempo_and_form_length():
    program = render_audio(AudioTrack("gen_2", WAV, 60.0, bpm_nominal=120), "A")
    assert program.bpm == 120 and program.form_beats == 120.0
    assert program.form_beats * 60.0 / program.bpm == 60.0  # длина в секундах — та же


@pytest.mark.parametrize("seconds, bpm", [(47.3, None), (183.456, None), (0.4, None), (61.7, 120), (48.0, None)])
def test_form_is_whole_bars_and_covers_the_file(seconds, bpm):
    """Клок владельца встаёт на границу формы, Renardo — на такт: форма не в целых тактах сдвигала старт трека на
    форму позже (живой прогон 13.10, ~49 с до песни). Файл звучит целиком, хвост тишины — меньше такта."""
    program = render_audio(AudioTrack("gen_4", WAV, seconds, bpm_nominal=bpm), "A")
    file_beats = seconds * program.bpm / 60.0
    assert program.form_beats % 4 == 0
    assert file_beats <= program.form_beats < file_beats + 4


def starts(program, forms=1.0):
    """На каких долях зазвучит файл, если дека простоит ``forms`` форм."""
    code = "\n".join(line.replace("Clock.next_bar()", "0") for line in program.code.splitlines())
    return [event.beat for event in program_events(code, forms * program.form_beats, loops=True)[1]]


@pytest.mark.parametrize("xfade_s, lead", [(0.0, 0.0), (1.5, 0.0), (1.5, 2.5)])
@pytest.mark.parametrize("passes", [1, 2, 7])
def test_a_short_file_sounds_again_and_again_and_then_stops(passes, xfade_s, lead):
    """«Хором на пять минут»: песня в 45 секунд звучит подряд, пока не выйдет срок. Ровно столько раз — и ни разу
    больше: нота на доле ``finished`` уходит раньше, чем владелец снимет деку."""
    once = render_audio(AudioTrack("choir", WAV, 24.1, bpm_nominal=92), "A", xfade_s=xfade_s, lead_beats=lead)
    program = render_audio(
        AudioTrack("choir", WAV, 24.1, bpm_nominal=92, passes=passes), "A", xfade_s=xfade_s, lead_beats=lead
    )
    assert program.form_beats == passes * once.form_beats
    assert starts(program) == [index * once.form_beats + lead for index in range(passes)]
    assert starts(program, forms=1.0 + 0.9 / passes) == starts(program)


def test_a_loop_file_repeats_without_a_dip():
    """Петля битбокса (rob_box_project#5542): 16 тактов на 90 ударах, конец ведёт в начало. Проходы стоят встык и без
    спада в секунду, а форма — ровно такты петли: округление длины файла лишнего такта тишины не добавляет."""
    seconds = 16 * 4 * 60 / 90
    for length in (seconds, round(seconds * 16000) / 16000):  # длина из wav — целые отсчёты
        program = render_audio(AudioTrack("beat", WAV, round(length, 3), bpm_nominal=90, loop=True), "A", once=False)
        assert program.form_beats == 64.0
        assert "atk=0.003, rel=0.003, amp=1, " in program.code
        assert starts(program, forms=3) == [0.0, 64.0, 128.0]
    song = render_audio(AudioTrack("song", WAV, 40.0, bpm_nominal=90), "A", once=False)
    assert "rel=1, " in song.code  # у обычного файла спад прежний


def test_unknown_deck_is_a_loud_error():
    with pytest.raises(RenderError, match="деки"):
        render_audio(AudioTrack("gen_3", WAV, 5.0), "Z")
