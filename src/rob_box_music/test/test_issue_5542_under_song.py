"""Новые слова на мелодию известной песни (rob_box_project#5542).

Живой ход 24.12.2026 14:16:53Z: «спой хором приглашение на день рождения под доктор дре стил». Напевы здесь выдуманные;
проверяется то, по чему песню узнают: слоги на её нотах, её мелодия рядом со словами, её темп.
"""

from dataclasses import replace

import pytest

from rob_box_music.arrange.choir import ChoirSong
from rob_box_music.arrange.choir_form import sing_form
from rob_box_music.arrange.under_song import carries, under_form
from test_issue_5542_new_song import SONG, SYLLABLES, _length

#: Напев на четыре такта: (миди, длина), ``None`` — пауза. Припев — он же октавой выше.
VERSE = ((57, 1), (60, 1), (59, 0.5), (57, 0.5), (55, 1), (57, 1), (57, 0.5), (59, 0.5), (60, 1.5), (None, 0.5),
         (62, 1), (60, 0.5), (59, 0.5), (57, 1), (59, 1), (55, 1), (55, 0.5), (55, 0.5), (57, 1.5), (None, 0.5))
CHORUS = tuple((midi and midi + 12, beats) for midi, beats in VERSE)
TUNE = VERSE + VERSE + CHORUS + CHORUS
CHORDS = ((9, 0, 4), (5, 9, 0), (0, 4, 7), (7, 11, 2))


def _notes(row, start=0.0):
    out, clock = [], start
    for midi, beats in row:
        if midi is not None:
            out.append((midi, clock, beats))
        clock += beats
    return tuple(out)


def _song(row=TUNE, bpm=96.0, per_bar=4.0, pulse=1.0, late=0.0, lines=()):
    """Песня с мелодией ``row``: на такт — аккорд и нота баса; ``late`` — на сколько долей мелодия отстаёт от такта."""
    bars = round(sum(beats for _midi, beats in row) / per_bar)
    tones = [CHORDS[bar % len(CHORDS)] for bar in range(bars)]
    bass = tuple((36 + chord[1], bar * per_bar, per_bar) for bar, chord in enumerate(tones))
    chords = tuple((bar * per_bar, per_bar, chord) for bar, chord in enumerate(tones))
    return ChoirSong(bpm, per_bar, 9, "minor", _notes(row, late), bass, lines, chords, pulse=pulse)


def _under(song, seconds=None, seed=3):
    return under_form(SONG, SYLLABLES, seed, song, seconds)


def _moved(row, step):
    return tuple((midi and midi + step, beats) for midi, beats in row)


def _heights(part):
    """Высота напева на каждой доле, где вступает его нота."""
    return {round(at, 3): midi for midi, at, _beats in part.tune}


def _on_notes(part):
    """Доля слогов, которые вступают вместе с нотой напева."""
    return sum(round(at, 3) in _heights(part) for _midi, at, _beats in part.melody) / len(part.melody)


def _steps(notes):
    return [there - here for (here, *_a), (there, *_b) in zip(notes, notes[1:])]


def _voices(form):
    """Партии хора: имя → ноты."""
    return {voice.name: voice.clip.notes for voice in sing_form(form).voices}


# --- слова на нотах ---


def test_words_are_sung_to_the_notes_of_the_song():
    form = _under(_song())
    assert [part.kind for part in form.parts] == ["intro", "quiet", "loud", "build", "loud"]
    for part in form.parts[1:]:
        heights = _heights(part)
        assert _on_notes(part) >= 0.8, part.kind
        assert all(midi == heights.get(round(at, 3), midi) for midi, at, _beats in part.melody), part.kind
    words = [word.text for part in form.parts[1:4] for word in part.words]
    assert len(words) == sum(len(SYLLABLES[line]) for line in SONG.lines) and form.lyric
    assert [form.parts[1].solo, form.parts[3].solo] == ["male", "female"]  # куплеты — разные голоса


def test_the_song_opens_with_its_own_tune_and_goes_on_its_own_bass():
    form = _under(_song())
    voices, opening = _voices(form), form.parts[0]
    assert _steps(voices["intro0_female"]) == _steps(
        [note for note in _notes(CHORUS) if note[1] < 4.0 * opening.bars])
    lifted = form.tonic - 2 - 9  # последний припев ещё на тон выше
    for name in ("intro0_bass", "quiet2_bass", "loud10_bass"):
        own = {(chord[1] + lifted) % 12 for chord in CHORDS[:2 if name == "intro0_bass" else 4]}
        assert {midi % 12 for midi, *_ in voices[name]} == own, name


@pytest.mark.parametrize("row, hummed", [
    ([(57 + step, 0.5) for step in (0, 3, 2, 0, 5, 3, 2, -2) * 16], 4),
    (([(57 + step, 1.0) for step in (0, 3, 2, 0, 5, 3, 2)] + [(None, 1.0)]) * 8, 0),
])
def test_a_busy_tune_is_hummed_beside_the_words_and_a_sung_one_is_not(row, hummed):
    """Нот больше, чем слогов, — по словам песню не узнать; слоги на всех нотах — подголосок пел бы то же самое."""
    voices = _voices(_under(_song(row, bpm=120.0)))
    assert sum(name.endswith("_tune") for name in voices) == hummed, sorted(voices)
    for name, notes in voices.items():  # голос поёт по одной ноте
        assert all(at + held <= later + 1e-6 for (_m, at, held, _s), (_n, later, *_) in zip(notes, notes[1:])), name


def test_words_with_a_pickup_take_the_pickup_of_the_tune():
    """Второй куплет начинается с двух безударных слогов, строка напева — с двух нот до такта."""
    line = ((60, 1), (60, 1), (62, 1), (64, 1), (62, 1), (60, 1), (59, 1), (55, 0.5), (59, 0.5))
    form = _under(_song(((None, 3), (55, 0.5), (59, 0.5)) + line * 8 + _moved(line * 8, 7)))
    (low, first, _long), (high, second, _short) = form.parts[3].melody[:2]
    assert (first, second, high - low) == (-1.0, -0.5, 59 - 55)


def test_the_bridge_is_the_tune_without_words():
    form = _under(_song(), 150)
    bridge = next(part for part in form.parts[1:] if not part.words)
    assert tuple(note for note in bridge.melody if note[1] >= 0) == form.parts[2].tune and not bridge.tune


def test_the_refrain_is_taken_from_the_loud_place():
    form = _under(_song())
    verse, refrain = (sum(midi for midi, *_ in part.melody) / len(part.melody) for part in form.parts[1:3])
    assert refrain >= verse + 9


def test_a_short_tune_goes_round():
    """Рингтон в два такта: куплет поётся по кругу, и мелодия под ним та же."""
    verse = _under(_song(VERSE[:10])).parts[1]
    assert _steps(verse.tune) == _steps(_notes(VERSE[:10] * 4)) and _on_notes(verse) >= 0.8


def test_words_wait_for_the_first_full_bar():
    """В первом такте — одна нота затакта: куплет начинается со второго."""
    late, straight = _under(_song(((None, 3), (55, 1)) + TUNE)), _under(_song())
    assert late.parts[1].tune == straight.parts[1].tune


def test_the_verse_starts_where_the_song_has_its_theme():
    """Рингтон назвал такт темы: до него в партитуре другая музыка, по ней песню не узнают."""
    song = _song(((52, 1), (53, 1), (52, 1), (50, 1)) * 8 + TUNE)
    named, plain, theme = (_steps(_under(made).parts[1].tune) for made in (replace(song, theme_bar=8), song, _song()))
    assert named == theme != plain


def test_a_note_of_the_bass_inside_the_tune_is_not_sung():
    """Рингтон одноголосный: ноты баса он вставляет прямо в мелодию."""
    row = [note for midi, beats in TUNE
           for note in (((midi, 0.75), (midi - 9, 0.25)) if beats == 1 else ((midi, beats),))]
    for part, clean in zip(_under(_song(row)).parts, _under(_song()).parts):
        assert _steps(part.tune) == _steps(clean.tune), part.kind


# --- в голосе ---


@pytest.mark.parametrize("shift", [-12, -5, 0, 7, 12])
def test_the_song_moves_into_the_voice(shift):
    form = _under(_song(_moved(TUNE, shift)))
    heights = [midi for part in form.parts for midi, *_ in part.melody]
    assert 52 <= min(heights) and max(heights) <= 78
    assert form.parts[-1].chords[-1][2][0] == (CHORDS[-1][0] + form.tonic - 9) % 12  # аккорды — туда же, куда ноты


@pytest.mark.parametrize("below", [3, 5, -24])
def test_a_verse_far_from_the_refrain_changes_its_octave_whole(below):
    """Поодиночке ноты у края голоса прыгали бы на октаву посреди слова."""
    form = _under(_song(_moved(VERSE + VERSE, -below) + CHORUS + CHORUS))
    verse = form.parts[1]
    assert _steps(verse.tune) == _steps(_notes(VERSE + VERSE))
    assert all(midi == _heights(verse).get(round(at, 3), midi) for midi, at, _beats in verse.melody)
    assert 52 <= min(midi for midi, *_ in verse.melody) and max(midi for midi, *_ in verse.melody) <= 78


def test_a_leap_wider_than_an_octave_is_sung_in_another_octave():
    leaps = tuple((midi and midi + (19 if index % 3 == 1 else 0), beats) for index, (midi, beats) in enumerate(VERSE))
    for part in _under(_song(leaps * 4)).parts[1:]:
        assert max(map(abs, _steps(part.tune))) > 12, part.kind
        line = len(SYLLABLES[SONG.verse[0]])
        assert max(map(abs, _steps(part.melody[:line]))) <= 12, part.kind


# --- темп и сетка ---


@pytest.mark.parametrize("bpm, stretch, sung, opening", [
    (96, 1, 96, 2),
    (180, 2, 90, 2),  # Still D.R.E. записан четвертями на 180: слова поют вдвое медленнее
    (60, 0.5, 120, 4),  # мелкие ноты на 60
    (170, 1, 140, 4),  # быстрее слов не разобрать
])
def test_the_tempo_is_the_one_words_keep_up_with(bpm, stretch, sung, opening):
    form = _under(_song([(midi, beats * stretch) for midi, beats in TUNE], bpm=float(bpm)))
    assert form.bpm == pytest.approx(sung) and form.parts[0].bars == opening  # вступление — от 4,5 секунд
    assert min(_on_notes(part) for part in form.parts[1:]) >= 0.8


@pytest.mark.parametrize("seconds", [20, 40, 60, 90, 120, 150, 170])
def test_a_length_moves_the_tempo_a_little(seconds):
    form = _under(_song(), seconds)
    assert abs(_length(form) - max(seconds, 26)) <= 1.5  # короче одного припева песни нет
    assert 0.92 * 96 - 0.1 <= form.bpm <= 1.08 * 96 + 0.1


def test_a_tune_that_lags_behind_the_bar_is_sung_on_the_beat():
    """Рингтон начинается с паузы в 1/32: слова вставали бы между битами."""
    straight, late = (_under(_song(late=lag)) for lag in (0.0, 0.125))
    assert [(part.melody, part.tune) for part in late.parts] == [(part.melody, part.tune) for part in straight.parts]


@pytest.mark.parametrize("per_bar, pulse", [(3.0, 1.0), (3.0, 1.5), (2.0, 1.0)])
def test_other_simple_meters_carry_words_too(per_bar, pulse):
    row = tuple((57 + step, 1.0 if index % 2 else 0.5) for index, step in enumerate((0, 3, 2, 0, 5, 3, 2, 0) * 8))
    song = _song(row, bpm=110.0, per_bar=per_bar, pulse=pulse)
    form = _under(song)
    assert form.per_bar == (4.0 if per_bar == 2.0 else per_bar) and form.pulse == pulse and carries(song)


# --- какая песня слова не несёт и где её мелодия ---


def test_a_song_words_do_not_fit_is_told_beforehand():
    sparse = tuple((57 + 12 * (index % 2), 4.0) for index in range(16))
    flat = tuple((57, beats) for _midi, beats in VERSE * 4)
    odd = _song(((57, 1.0), (60, 0.5), (62, 1.0)) * 16, per_bar=2.5)
    for song in (_song(sparse), _song(flat), odd):  # редкие ноты; одна нота; размер 5/8
        assert not carries(song)
        with pytest.raises(ValueError, match="не ложатся"):
            _under(song)


@pytest.mark.parametrize("row, turn", [
    (TUNE, lambda number, at: int(at // 4) % 2),  # по такту
    ([(57 + step, 1 if index % 3 else 2) for index, step in enumerate((0, 3, 2, 0, 5, 3) * 16)],
     lambda number, at: number % 2),  # по ноте
])
def test_a_tune_two_parts_share_is_taken_whole(row, turn):
    """Партии ведут мелодию по очереди: у каждой одни дыры."""
    lines = tuple(tuple(note for number, note in enumerate(_notes(row)) if turn(number, note[1]) == half)
                  for half in (0, 1))
    shared, whole = _under(_song(row, lines=lines)), _under(_song(row))
    assert [part.melody for part in shared.parts] == [part.melody for part in whole.parts]
