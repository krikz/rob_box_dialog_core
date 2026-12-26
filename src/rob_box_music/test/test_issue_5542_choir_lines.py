"""rob_box_project#5542: песню со словами начинают и кончают целой строкой.

По тактам хор замолкал на «so they gave me a tin hat and»: следующая строка начинается до тактовой черты.
Ноты синтетические — четверть на слог, такт на четыре.
"""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from rob_box_music.arrange import choir_lines as cl
from rob_box_music.arrange import choir_parts as cp
from rob_box_music.arrange import score_words as sw
from test_issue_5542_score_words import lyric, song_with, spell

#: Две строки по шесть слогов: вторая начинается на третьей четверти второго такта.
TWO_LINES = "all is calm all is bright. All is calm all is bright."


def song_of(text, beats, step=1.0, **over):
    return song_with(lyric(text, over.pop("start", 0.0), step), beats=beats, **over)


@pytest.mark.parametrize("text, cost", [
    ("night. all", 0.0), ("night! all", 0.0), ('night." all', 0.0),
    ("night, All", 2.0), ("night, all", 5.0), ("night All", 5.0),
    ("night all", None), ("night I", None), ("night I'll", None),  # «I» с заглавной и посреди строки
])
def test_a_line_ends_where_the_text_says_so(text, cost):
    breaks = cl.line_breaks(song_of(text, 2))
    assert [one.cost for one in breaks] == ([] if cost is None else [cost]) + [0.0]
    assert breaks[-1] == cl.Break(2.0, math.inf, 0.0)


def test_a_rest_after_a_word_ends_the_line_too():
    song = song_with((*lyric("night"), *lyric("all is calm", 4.0)), beats=8)
    gap = replace(song, lead=tuple(note for note in song.lead if note[1] not in (1.0, 2.0, 3.0)))
    assert cl.line_breaks(gap)[0] == cl.Break(1.0, 4.0, 5.0)
    assert cl.line_breaks(song)[0] != cl.Break(1.0, 4.0, 5.0)  # распев до самой следующей ноты — не пауза


def test_a_word_split_by_the_bar_is_never_the_end():
    assert cl.line_breaks(song_of("ho-ly night", 3)) == [cl.Break(3.0, math.inf, 0.0)]


@pytest.mark.parametrize("bars, whole", [
    (1, (2, 6.0)),  # строка кончается во втором такте; его третья доля — уже новая строка
    (2, (2, 6.0)),
    (3, (3, math.inf)),
])
def test_the_song_ends_with_the_line(bars, whole):
    song = song_of(TWO_LINES, 12)
    assert cl.whole_end(song, bars, 0.0, 99.0) == whole


def test_far_or_too_short_lines_leave_the_end_where_it_was():
    song = song_of(TWO_LINES, 12)
    assert cl.whole_end(song, 9, 0.0, 99.0) == (9, math.inf)  # до конца строки больше восьми секунд
    assert cl.whole_end(song, 2, 10.0, 99.0) == (2, math.inf)
    assert cl.whole_end(replace(song, lyrics=()), 2, 0.0, 99.0) == (2, math.inf)


@pytest.mark.parametrize("first, start", [(0, 0.0), (1, 6.0), (2, 8.0)])
def test_the_song_starts_with_a_line(first, start):
    """С середины строки солист не поёт: ждёт следующую; ждать некого — поёт сразу."""
    assert cl.whole_start(song_of(TWO_LINES, 48), first) == start


LINE = "all is calm all is bright all is calm all is bright."  # двенадцать слогов


@pytest.mark.parametrize("verse, first, bar", [
    (lyric(LINE * 4, 40.0), 0, 10),  # слов хватает, но первые десять тактов играют без них
    (lyric(LINE * 4, 40.0), 12, 12),
    (lyric(LINE, 100.0), 0, 25),  # «Sweet Child O' Mine»: сорок пять секунд рифа, а слова — после
    ((*lyric("oh oh.", 8.0), *lyric(LINE * 2, 120.0)), 2, 30),  # «Radioactive»: «oh, oh» и проигрыш
    (lyric("all is calm all is bright", 160.0), 0, 0),  # слов на всю песню шесть: они её не ведут
    ((), 5, 5),
])
def test_the_song_is_sung_from_where_its_words_are(verse, first, bar):
    song = song_with(*([verse] if verse else []), beats=176)
    song = replace(song, words=tuple(tuple((at, sw.Sound("a")) for at, _text, _last in words) for words in song.lyrics))
    assert cl.worded_bar(song, first, 45.0) == bar
    assert song.seconds(song.bars) > cp.LONGEST_SECONDS
    if not first:  # вступление — не дольше десяти секунд: четыре такта
        assert cp.late_start(song, cp.lead_of(song)) == max(0, bar - 4)


def test_the_soloist_stops_before_the_next_line_and_the_bars_are_whole():
    text = " ".join(["all is calm all is calm all is bright."] * 20)  # строка — девять долей, такт — четыре
    song = sw.worded(song_of(text, 176), spell)
    assert song.seconds(song.bars) > cp.LONGEST_SECONDS
    plan = cp.arrange_choir(song)
    solo = [voice.at + note[1] for voice in plan.voices if voice.group == "lead" and not voice.name.startswith("final")
            for note in voice.clip.notes]
    assert (max(solo) + 1) % 9 == 0 and max(solo) < plan.bars * 4 <= max(solo) + 1 + 4
    assert cp.arrange_choir(replace(song, words=())).bars != plan.bars or (max(solo) + 1) % 4 == 0
