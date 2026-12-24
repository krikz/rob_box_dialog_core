"""Темп и тональность словами человека (rob_box_project#3845): разбор фразы и промта, план сета, готовые треки.

Живой случай 22.10: Шифу прислал в Telegram промт диджею — «BPM: 83/4 = ~124.5 BPM», «Тональность: C Major / E
Phrygian», — а сет сыграл обычный клуб на 123 BPM. Названное человеком теперь важнее таблиц стиля и ответа модели.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from rob_box_music import knowledge as kn
from rob_box_music import reasoner as rz
from rob_box_music.arrange.compose import compose
from rob_box_music.set_image import SetSound
from rob_box_music.set_plan import seeded_plan
from rob_box_music.sound_ask import MODE_STEPS, SoundAsk, blank_sound, named_bpm, named_keys, sound_ask
from rob_box_music.source import CacheTrack, SourceContext, set_cache, source_ask
from rob_box_music.theme import seeded_profile, style_at

#: Строки промта Шифу, в которых названы темп и тональность, и строки, похожие на них.
PROMPT = """BPM: 83/4 = ~124.5 BPM (идеально для progressive trance).
Тональность: C Major / E Phrygian (мрачная, но эйфорическая).
; OPENING FX ARP (C5 Major arpeggio)
opening_fx:d=4,o=5,b=124:c,e,g,a,b,a,g,e
| Kick | 0 | 0.5 | C1 | 100 | - | - | BD hit |
3. Сохрани тональность C/E, BPM 124.5, атмосферу Stranger Things."""
C_MAJOR, E_PHRYGIAN = (0, "major"), (4, "phrygian")
ASKED = SoundAsk(125, (C_MAJOR, E_PHRYGIAN))
STYLES = sorted(kn.STYLES)


# ── Темп ─────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,bpm", [
    ("BPM: 83/4 = ~124.5 BPM", 124.5), ("сохрани BPM 124,5", 124.5), ("130 бпм", 130), ("BPM=174", 174),
    ("120-130 bpm", 125), ("BPM 120–130", 125), ("темп 120-130", 125), ("темп 130bpm", 130), ("tempo: 96", 96),
    ("в темпе 130", 130), ("темп 128, ля минор", 128), ("темп около 140", 140),
    ("125 ударов в минуту", 125), ("125 уд/мин", 125), ("125 уд. в мин", 125),
    ("на 5 треков 140 BPM", 140), ("130 BPM на 20 минут", 130), ("в 1980 году 120 BPM", 120),
    ("200 BPM", 200),  # вне пределов темпа: об этом говорят человеку
])
def test_tempo_is_read_from_digits(text, bpm):
    assert named_bpm(text) == bpm


@pytest.mark.parametrize("text,bpm", [
    ("сто тридцать ударов в минуту", 130), ("в темпе ста двадцати ударов в минуту", 120), ("темп сто сорок", 140),
    ("сто двадцать восемь бпм", 128), ("сто восемнадцать бпм", 118), ("девяносто би пи эм", 90), ("двести бпм", 200),
    ("на пять треков сто сорок бпм", 140), ("сыграй семь сорок в темпе сто десять", 110),
    ("сто двадцать пять бит в минуту", 125), ("темп сто двадцать - сто тридцать", 125),
    ("сто двадцать сто тридцать ударов в минуту", 125), ("трек десять сто сорок бпм", 140),
])
def test_tempo_is_read_from_spoken_numbers(text, bpm):
    assert named_bpm(text) == bpm


@pytest.mark.parametrize("text", [
    "", None, "темп на 20 процентов выше", "темп на 100 процентов выше", "темп держи 90 минут", "темп как в 90-х",
    "имя:d=4,o=5,b=124:8c", "сет на 90-е", "темперамент 120", "темп на двадцать процентов выше", "семь сорок",
    "сет на тридцать минут", "темп побыстрее", "темп 200", "| Kick | 0 | 0.5 | C1 | 100 |",
])
def test_not_a_tempo(text):
    assert named_bpm(text) is None


def test_tempo_outside_the_limits_is_named_but_not_taken():
    low, high = kn.BPM_RANGE
    assert [sound_ask(f"{bpm} BPM").bpm for bpm in (low - 1, low, high, high + 1)] == [None, low, high, None]
    assert sound_ask("124.5 BPM").bpm == 125 and sound_ask("126.4 BPM").bpm == 126


# ── Тональность ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,keys", [
    ("C Major / E Phrygian", (C_MAJOR, E_PHRYGIAN)), ("сохрани тональность C/E, BPM 124.5", (C_MAJOR,)),
    ("F# minor", ((6, "minor"),)), ("F-sharp minor", ((6, "minor"),)), ("Db major", ((1, "major"),)),
    ("Bb minor", ((10, "minor"),)), ("A-flat major", ((8, "major"),)), ("E dur", ((4, "major"),)),
    ("D min.", ((2, "minor"),)), ("C мажор", (C_MAJOR,)), ("c# минор", ((1, "minor"),)),
    ("в ля миноре", ((9, "minor"),)), ("си-бемоль минор", ((10, "minor"),)), ("до-диез минор", ((1, "minor"),)),
    ("до минор", ((0, "minor"),)), ("ми фригийский", (E_PHRYGIAN,)), ("соль миксолидийский", ((7, "mixolydian"),)),
    ("фа лидийский", ((5, "lydian"),)), ("ре дорийского лада", ((2, "dorian"),)),
    ("тональность: Am", ((9, "minor"),)), ("key of F#m, dark", ((6, "minor"),)), ("key: C#m", ((1, "minor"),)),
    ("в тональности D", ((2, "major"),)), ("сет в a minor", ((9, "minor"),)),
    ("E minor, потом ещё раз E minor", ((4, "minor"),)),
])
def test_key_is_read_in_the_order_of_the_text(text, keys):
    assert named_keys(text) == keys


@pytest.mark.parametrize("text", [
    "", None, "C5 Major arpeggio", "Cmaj7", "Gmaj7", "от мажора до минора", "до минора", "до минорных", "в миноре",
    "with a minor twist", "тональность Dark", "key change", "минорный сет", "| Pad | E2,G2,B2 | 40 |",
])
def test_not_a_key(text):
    assert named_keys(text) == ()


def test_prompt_of_shifu():
    assert sound_ask(PROMPT) == ASKED and ASKED.tags == "125 BPM, C major"


@pytest.mark.parametrize("ask,words", [
    (ASKED, "темп 125 и тональность до мажор"), (SoundAsk(bpm=140), "темп 140"), (SoundAsk(), ""),
    (SoundAsk(keys=((6, "minor"),)), "тональность фа диез минор"),
    (SoundAsk(keys=(E_PHRYGIAN,)), "тональность ми фригийский"),
])
def test_named_sound_is_said_in_russian(ask, words):
    assert ask.words == words


# ── Тема без слов о звуке ────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,left", [
    ("сет про космос 125 bpm", "сет про космос"), ("сет бпм 140 на тему киберпанк", "сет на тему киберпанк"),
    ("замути сет про космос в темпе 125 на 30 минут", "замути сет про космос в на 30 минут"),
    ("сыграй сет сто тридцать ударов в минуту", "сыграй сет"), ("сет в темпе около 130 BPM", "сет в"),
    ("сет в темпе сто двадцать четыре про космос", "сет в про космос"), ("бпм сто сорок про космос", "про космос"),
    ("сет сто двадцать сто тридцать ударов в минуту", "сет"),
    ("сет в ля миноре про зиму", "сет в про зиму"), ("сет в тональности до мажор", "сет в"),
    ("лунную сонату до диез минор", "лунную сонату"), ("сет про космос, key: F#m", "сет про космос,"),
])
def test_tempo_and_key_are_not_words_of_the_theme(text, left):
    blank = blank_sound(text)
    assert blank.split() == left.split() and len(blank) == len(text)


@pytest.mark.parametrize("text", [
    "", "сет про космос", "сет про темп большого города", "семь сорок", "сет на тридцать минут", "сет примерно на час",
    "до минора", "тональность",
])
def test_text_without_a_named_sound_stays_as_it_is(text):
    assert blank_sound(text) == text


# ── Названное поверх решённого ───────────────────────────────────────────────────────────────────────────────

def test_nothing_named_changes_nothing():
    sound = SetSound(("breaks",), 128, 9, "minor")
    assert not SoundAsk() and SoundAsk().tags == "" and SoundAsk().over(sound) == sound
    assert SoundAsk().key_in(("minor",)) is None and SoundAsk().fits("любые теги")


def test_named_sound_replaces_the_sound_of_the_model():
    sound = SetSound(("breaks",), 128, 9, "minor")
    assert ASKED.over(sound) == SetSound(("breaks",), 125, 0, "major")
    assert SoundAsk(bpm=140).over(sound) == replace(sound, bpm=140)
    assert SoundAsk(keys=((6, "minor"),)).over(sound) == replace(sound, root=6)


def test_key_is_put_into_a_mode_of_the_style():
    assert ASKED.key_in(("minor", "major")) == C_MAJOR
    assert ASKED.key_in(("minor", "phrygian")) == E_PHRYGIAN, "вторую названную тональность стиль играет"
    assert ASKED.key_in(("minor", "dorian")) == (9, "minor"), "ни одной не играет — те же ноты в первом ладу стиля"


@pytest.mark.parametrize("tags,fits", [
    ("trance, 125 BPM, C major", True), ("trance, 128 BPM, E phrygian", True), ("trance, 122 BPM, A minor", True),
    ("trance, 129 BPM, C major", False), ("trance, 125 BPM, C minor", False), ("trance, 125 BPM", False),
    ("trance, C major", False), ("", False),
])
def test_ready_track_fits_when_its_tags_name_the_same_sound(tags, fits):
    assert ASKED.fits(tags) is fits


def test_cache_gives_a_set_only_tracks_of_the_named_sound():
    def made(name, tags):
        return CacheTrack(name, "Set", style_key="club", group=name, prompt=f"{kn.GEN_STYLES['club'].tags}, {tags}")

    ctx = SourceContext(cache=(made("same", "126 BPM, A minor"), made("fast", "138 BPM, A minor"), made("silent", "")))
    club = source_ask("клубный сет")
    assert {track.id for track in set_cache(club, ctx)} == {"same", "fast", "silent"}
    assert [track.id for track in set_cache(replace(club, sound=ASKED), ctx)] == ["same"]
    assert [track.id for track in set_cache(replace(club, sound=SoundAsk(bpm=138)), ctx)] == ["fast"]


# ── План синта ───────────────────────────────────────────────────────────────────────────────────────────────

def _plan(style, ask, seed=7, **fields):
    return seeded_plan(seeded_profile("очень странные дела", style), seed, n_tracks=4, ask=ask, **fields)


@pytest.mark.parametrize("style", STYLES)
def test_plan_keeps_the_named_tempo_and_one_key(style):
    plan = _plan(style, ASKED)
    root, mode = ASKED.key_in(kn.STYLES[style].modes)
    assert (plan.bpm, plan.profile.mode, plan.key_named) == (125, mode, True) and mode in kn.STYLES[style].modes
    assert {plan.root(no) for no in range(1, 8)} == {root}, "тоника одна и за концом плана"
    notes = {(root - MODE_STEPS[mode]) % 12, (C_MAJOR[0] - MODE_STEPS[C_MAJOR[1]]) % 12}
    assert len(notes) == 1, "ноты — те, что назвал человек"


@pytest.mark.parametrize("style", STYLES)
def test_track_plays_in_the_named_tempo_and_key(style):
    plan = _plan(style, ASKED)
    track = compose(plan, 2)
    assert (track.bpm, track.key.root, track.key.mode) == (125, plan.root(2), plan.profile.mode)


def test_only_the_tempo_was_named():
    plan = _plan("club", SoundAsk(bpm=122))
    assert plan.bpm == 122 and plan.genre == "deep" and not plan.key_named
    assert len({plan.root(no) for no in range(1, 5)}) > 1, "ход тоники прежний"


def test_only_the_key_was_named():
    plan = _plan("club", SoundAsk(keys=((6, "minor"),)))
    low, high = kn.STYLES["club"].genre_windows[plan.genre].bpm
    assert low <= plan.bpm <= high and (plan.root(1), plan.profile.mode) == (6, "minor")


@pytest.mark.parametrize("style", STYLES)
def test_plan_without_a_named_sound_is_the_same(style):
    profile = seeded_profile("очень странные дела", style)
    for seed in range(5):
        assert _plan(style, SoundAsk(), seed) == seeded_plan(profile, seed, n_tracks=4)


def test_model_does_not_change_the_named_mode():
    ref = rz.Refinement("cyber", "phrygian", ("axelf_3",), (3, 4, 5, 4))
    named = _plan("club", SoundAsk(keys=((6, "minor"),)))
    assert rz.apply(named, ref).profile.mode == "minor" and rz.apply(named, ref).root(3) == 6
    assert rz.apply(_plan("club", SoundAsk()), ref).profile.mode == "phrygian"


@pytest.mark.parametrize("bpm,style", [(60, "lofi"), (85, "lofi"), (110, "synthwave"), (125, "club"), (138, "club"),
                                       (145, "rave"), (174, "dnb"), (180, "dnb")])
def test_style_by_tempo_alone(bpm, style):
    assert style_at(bpm) == style


@pytest.mark.parametrize("bpm,theme_style,style", [
    (110, "jazz", "jazz"), (125, "rock", "rock"), (125, "synthwave", "club"), (150, "chiptune", "chiptune"),
    (174, "chiptune", "dnb"), (100, "lofi", "synthwave")])
def test_style_of_the_theme_stays_while_it_plays_at_the_tempo(bpm, theme_style, style):
    assert style_at(bpm, theme_style) == style
