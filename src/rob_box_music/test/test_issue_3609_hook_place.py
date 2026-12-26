"""Хук сета стоит на своей доле такта (rob_box_project#3609): «В лесу родилась ёлочка» — «ле-» на «раз», а не «в».

Наши песни пишут затакт паузой перед ним: ``2p.,g,4e`` — три доли паузы, на четвёртой «в», потом сильная доля. Хук эту
паузу срезал, как у любого рингтона, и под первую бочку вставал затакт: в сете шли со сдвигом 49 песен из 101. Теперь
размер записи сказан в заголовке (``m=4/4``), и её такты считаются от начала.
"""

from __future__ import annotations

import pytest

from rob_box_music.arrange import hook as hooks
from rob_box_music.rtttl import parse_rtttl, rtttl_meter

#: Восемь тактов по четвертям: первая нота такта — своя у каждого.
TUNE = ",".join(f"{first},e,g,e" for first in ("c", "d", "f", "a", "c", "d", "f", "c"))


def placed(notes: str, meter: str = ",m=4/4", bpm: int = 120):
    """Начало хука: ``[(доля, MIDI)]``."""
    hook, _key = hooks.from_rtttl(f"x:d=4,o=5,b=120{meter}:{notes}", "x", bpm, 0, "major")
    return [(event.beat, event.midi) for event in hook.notes]


@pytest.mark.parametrize("before", ["2p.,g", "2p.,8p,8g", "2p,8g,8g,8g,8g", "1p,2p.,g"])
def test_the_upbeat_does_not_take_the_first_beat(before):
    """Затакт отброшен: первая доля хука — первая сильная доля песни, сколько бы нот ни стояло перед ней."""
    assert placed(f"{before},{TUNE}") == placed(TUNE)


def test_the_upbeat_of_the_next_phrase_stays_in_the_loop():
    """Хук ходит по кругу: на месте затакта звучит затакт следующей фразы — последняя четверть восьмого такта."""
    phrase = ",".join(["c,e,f"] + ["g,c,e,f"] * 7)
    assert placed(f"2p.,g,{phrase},g,c")[-2:] == [(30.0, 77), (31.0, 79)]


@pytest.mark.parametrize("rest, beat", [("8p", 0.5), ("p", 1.0), ("p.", 1.5)])
def test_a_song_that_starts_after_the_beat_keeps_its_rest(rest, beat):
    """Первая нота в первой половине такта — не затакт: такт её, и пауза перед ней слышна."""
    assert placed(f"{rest},{TUNE}")[0] == (beat, 72)


def test_a_note_tied_over_the_bar_line_sounds_from_the_line():
    assert placed(f"2p.,8p,2g,p.,{TUNE}")[:2] == [(0.0, 79), (3.0, 72)]


@pytest.mark.parametrize("rest", ["32p", "8p", "2p."])
def test_a_ringtone_has_no_bars_and_starts_with_its_first_note(rest):
    """Размер не сказан — пауза в начале ничего не значит: с нотами партитур она сошлась у десяти рингтонов из 36."""
    assert placed(f"{rest},{TUNE}", meter="")[:4] == placed(TUNE, meter="")[:4]


def test_the_place_follows_the_tempo_of_the_track():
    """Песня вдвое быстрее трека звучит вдвое мельче, и затакт — тоже: сильная доля остаётся на сильной."""
    slow = [(beat, midi) for beat, midi in placed(f"8p,{TUNE}", bpm=60) if beat < 2]
    assert slow == [(0.25, 72), (0.75, 76), (1.25, 79), (1.75, 76)]


@pytest.mark.parametrize("code, meter", [
    ("x:d=4,o=5,b=120,m=3/4:c", (3, 4)), ("x:m=6/8,d=4:c", (6, 8)), ("x:d=4,o=5,b=120:c", None), ("не rtttl", None),
])
def test_the_meter_is_read_from_the_header(code, meter):
    assert rtttl_meter(code) == meter


def test_the_meter_does_not_change_the_notes():
    assert parse_rtttl("x:d=4,o=5,b=120,m=4/4:2p.,g,e") == parse_rtttl("x:d=4,o=5,b=120:2p.,g,e")
