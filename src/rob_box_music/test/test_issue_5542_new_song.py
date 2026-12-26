"""Новая песня хора (rob_box_project#5542): слоги строк → ритм, мелодия, форма и партии.

Слово Шифу 24.12.2026: «я прошу его сочинить и спеть хором, но он чот не может так». Слова песни и слоги с ударениями
здесь готовые; проверяется то, что слышно: ударение на сильной доле, вдох между строчками, мелодия в диапазоне голоса и
солист, которого не заглушает хор.
"""

import json
import random
from dataclasses import replace

import pytest

from rob_box_music.arrange.choir import BASS_RANGE, BODIES, NAH, ChoirPlan
from rob_box_music.arrange.choir_form import Form, Part, bass_line, raised, sing_form
from rob_box_music.arrange.choir_parts import WORDS_UNDER
from rob_box_music.arrange.new_song import SongText, new_form
from rob_box_music.arrange.tune import CHORUS, VERSE, SungLine, notes_of, semitones, tune
from rob_box_music.arrange.verse import COMMON, STRESS_MARK, Syllable, line_steps, syllables_of
from rob_box_music.render.chimera import plan_jobs

VOWELS = "аеёиоуыэюя"
VERSE_ONE = ("На́ша ёлка до небе́с", "К не́й пришёл дрему́чий ле́с", "Ку́рит тру́бку Де́д Моро́з", "Он пода́рки нам принёс")
REFRAIN = ("Э́й, ребя́та, вы́ше но́с", "К на́м приеха́л Дед Моро́з", "Кто́ не спря́тался, тот на́ш", "Подпева́й, весёлый ма́рш")
VERSE_TWO = ("Снегови́к метёт поро́г", "За́яц е́ст большо́й пиро́г", "Во́лк танцу́ет с фонарём", "Мы́ сейча́с ещё споём")


def engine(line):
    """Ответ движка голоса на строку: слоги с ударением, конец слова и конец фразы."""
    items = []
    for word in line.replace(",", "").split():
        letters, spots = word.replace(STRESS_MARK, ""), []
        for letter in word:
            if letter == STRESS_MARK:
                spots[-1] = True
            elif letter.lower() in VOWELS:
                spots.append(letter in "ёЁ")
        parts, onset, text = [], [], ""
        for letter in letters:
            sound = {"ipa": "ɾ" if letter.lower() == "р" else letter.lower()}
            text += letter
            if letter.lower() in VOWELS:
                parts.append({"text": text, "onset": onset, "nucleus": {"ipa": letter.lower()}, "coda": []})
                onset, text = [], ""
            else:
                onset.append(sound)
        if parts:
            parts[-1]["coda"] = onset
            parts[-1]["text"] += text
        for part, stress in zip(parts, spots):
            part["nucleus"]["stress"] = int(stress)
            items.append({**part, "wordEnd": part is parts[-1], "phraseEnd": False})
    items[-1]["phraseEnd"] = True
    return items


SONG = SongText(VERSE_ONE, REFRAIN, VERSE_TWO, title="Ёлка до небес")
SYLLABLES = {line: engine(line) for line in SONG.lines}


def _line(text, chords=(0, 4), seed=1, like=(), after=()):
    sung = syllables_of(engine(text))
    return SungLine(sung, line_steps(sung, COMMON, random.Random(seed), like, after), chords, COMMON)


def _sung(sound):
    return json.loads(sound.raw)


# --- слоги ---


def test_a_russian_syllable_is_made_audible():
    """Одиночный удар «р» в пении пропадал, а согласные съедали гласный: распознаватель слышал половину слов."""
    first, second = (_sung(syllable.sound) for syllable in syllables_of(engine("у́тро")))
    assert second["onset"] == [{"ipa": "т"}, {"ipa": "r", "dur": 0.07}]
    assert first["onsetShare"] == second["onsetShare"] == 0.5


P, T = {"ipa": "p", "aspirated": False}, {"ipa": "t", "aspirated": False}
GLIDE = {"ipa": "j", "dur": 0.025}


@pytest.mark.parametrize("text, sounds, sung", [
    ("по", [{"ipa": "p"}], [P]),  # английское придыхание: «по степи» слышалось «к тебе»
    ("пи", [{"ipa": "p"}, GLIDE], [{**P, "palatalized": True}]),
    ("сте", [{"ipa": "s"}, {"ipa": "t"}, GLIDE], [{"ipa": "s"}, {**T, "palatalized": True}]),
    ("ле", [{"ipa": "l"}, GLIDE], [{"ipa": "l", "palatalized": True}]),  # с «й» «поле» слышалось как «поре»
    ("ре", [{"ipa": "ɾ"}, GLIDE], [{"ipa": "r", "dur": 0.07}, GLIDE]),  # без него «берёза» — как «бельоза»
    ("чи", [{"ipa": "tʃ"}, GLIDE], [{"ipa": "tʃ"}]),  # «ч» и «щ» мягкие сами
    ("ще", [{"ipa": "ʃ", "dur": 0.18}, GLIDE], [{"ipa": "ʃ", "dur": 0.18}]),
    ("мья", [{"ipa": "m"}, GLIDE, {"ipa": "j"}], [{"ipa": "m", "palatalized": True}, {"ipa": "j"}]),  # «й» настоящее
    ("я", [{"ipa": "j"}], [{"ipa": "j"}]),
    ("го", [{"ipa": "g"}], [{"ipa": "g"}]),
])
def test_consonants_are_sung_in_russian(text, sounds, sung):
    """Движок ставил за мягкой согласной короткое «й», а «п», «т», «к» пел с придыханием, как в английском."""
    nucleus = {"ipa": "o", "stress": 1}
    item = {"text": text, "onset": sounds, "nucleus": nucleus, "coda": sounds, "wordEnd": True}
    got = _sung(syllables_of([item])[0].sound)
    assert got["onset"] == got["coda"] == sung and got["nucleus"] == nucleus


def spoken(*syllables):
    """Слоги слова: (текст, согласные до гласного, гласный, согласные после); ударный — со знаком или с «ё»."""
    return [{"text": text, "onset": [{"ipa": sound} for sound in onset], "coda": [{"ipa": sound} for sound in coda],
             "nucleus": {"ipa": vowel, "stress": int(STRESS_MARK in text or "ё" in text)},
             "wordEnd": number == len(syllables)} for number, (text, onset, vowel, coda) in enumerate(syllables, 1)]


@pytest.mark.parametrize("word, sung", [
    ([("хо", "x", "o", ""), ("ро", "ɾ", "o", ""), ("шо́", "ʂ", "o", "")], "aao"),
    ([("пи", "p", "i", ""), ("ло́т", "ɫ", "o", "t")], "io"),
    ([("ё", "j", "o", ""), ("ло", "ɫ", "o", ""), ("чка", "k", "a", "")], "oaa"),  # «ё» ударная без знака
    ([("ра́", "ɾ", "a", ""), ("ди", "d", "i", ""), ("о", "", "o", "")], "aio"),  # голое «о» в конце остаётся
    ([("под", "p", "o", "d")], "a"),  # предлог безударен: «пад гарой»
    ([("от", "", "o", "t")], "a"),
    ([("о", "", "o", "")], "o"),
    ([("до́м", "d", "o", "m")], "o"),
    ([("пи", "p", "i", ""), ("лот", "ɫ", "o", "t")], "io"),  # ударение не отмечено — как прочёл движок
    ([("to", "t", "o", "")], "o"),
])
def test_an_unstressed_o_is_sung_as_a(word, sung):
    """Движок окал: «хОрОшО». По-русски так не поют."""
    line = syllables_of(spoken(*word))
    assert "".join(_sung(syllable.sound)["nucleus"]["ipa"] for syllable in line) == sung


def test_a_foreign_syllable_is_left_to_the_engine():
    item = {"text": "row", "onset": [{"ipa": "ɾ"}], "nucleus": {"ipa": "oʊ", "stress": 1}, "coda": [{"ipa": "t"}],
            "wordEnd": True}
    sung = _sung(syllables_of([item])[0].sound)
    assert sung["onset"] == [{"ipa": "ɾ"}] and sung["coda"] == [{"ipa": "t"}] and "onsetShare" not in sung


def test_the_accent_of_a_syllable_and_the_breath_of_a_line():
    line = syllables_of(engine("на до́м, моро́з"))
    assert [syllable.accent for syllable in line] == [0.2, 0.55, 0.0, 1.0]  # служебное, короткое, безударный, ударный
    assert [syllable.word_end for syllable in line] == [True, True, False, True]
    assert [_sung(syllable.sound)["phraseEnd"] for syllable in line] == [False, False, False, True]


@pytest.mark.parametrize("before", ["", "к "])
def test_a_pronoun_yields_its_stress_to_the_neighbour(before):
    """«Приношу́ тебе́ ча́шку»: сильная доля нужна «чашке»; предлог движок приклеивает к слову."""
    items = engine("тебе́")
    items[0]["text"] = before + items[0]["text"]
    assert [syllable.accent for syllable in syllables_of(items)] == [0.0, 0.55]


# --- ритм ---


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("text", [*VERSE_ONE, *REFRAIN, *VERSE_TWO])
def test_a_stressed_syllable_falls_on_a_beat(text, seed):
    """Мутация: _ACCENT_LOST = 0 — ударение уходит на слабую восьмую."""
    line = _line(text, seed=seed)
    strong = [at for syllable, at in zip(line.syllables, line.steps) if syllable.accent == 1.0]
    assert all(COMMON.weight(at) >= 0.45 for at in strong), (text, line.steps)
    assert list(line.steps) == sorted(set(line.steps)) and line.steps[-1] < COMMON.steps - 1


def test_a_line_leaves_a_breath_to_the_next_one():
    """Затакт не наступает на конец прошлой строки, даже длинной."""
    pickups = 0
    for seed in range(20):
        for long_line in ("Ку́рит тру́бку Де́д Моро́з", "Бе́лый сне́г летит на го́род мо́й"):
            first = _line(long_line, seed=seed)
            after = _line("Он пода́рки нам принёс", seed=seed, after=first.steps)
            assert after.steps[0] + COMMON.steps - first.steps[-1] >= 2
            pickups += after.steps[0] < 0
    assert pickups  # затакт в этой строке бывает


def test_a_like_line_keeps_its_rhythm():
    """Строка с тем же рисунком ударений ложится на те же восьмые: напев узнаётся."""
    straight = (0, 2, 4, 6, 8, 10, 12)

    def shared(like):
        lines = [_line("За́яц е́ст большо́й пиро́г", seed=seed, like=like) for seed in range(10)]
        return sum(len(set(straight).intersection(line.steps)) for line in lines)

    assert shared(straight) > shared(())


# --- мелодия ---


def _verse(seed, lines=VERSE_ONE, chords=(0, 4, 5, 3, 0, 4, 3, 4)):
    chance = random.Random(seed)
    return [_line(text, chords[2 * row:2 * row + 2], seed) for row, text in enumerate(lines)], chance


@pytest.mark.parametrize("seed", range(8))
def test_a_tune_stays_in_its_range_and_comes_home(seed):
    lines, chance = _verse(seed, REFRAIN, (0, 4, 5, 3, 0, 4, 4, 0))
    rows = tune(lines, CHORUS, chance)
    degrees = [degree for row in rows for degree in row]
    assert [len(row) for row in rows] == [len(line.syllables) for line in lines]
    assert CHORUS.low <= min(degrees) and max(degrees) <= CHORUS.high
    assert degrees[-1] % 7 == 0  # припев кончается тоникой
    assert max(abs(there - here) for row in rows for here, there in zip(row, row[1:])) <= 5
    held = [(degree - place.chord) % 7 in (0, 2, 4)
            for line, row in zip(lines, rows) for place, degree in zip(line.places(), row) if place.held]
    assert sum(held) >= 0.85 * len(held), held


def test_the_second_verse_is_sung_to_the_tune_of_the_first():
    lines, chance = _verse(3)
    first = tune(lines, VERSE, chance)
    kept = [dict(zip(line.steps, row)) for line, row in zip(lines, first)]
    again = tune(lines, VERSE, random.Random(99), kept)
    same = [here == there for old, new in zip(first, again) for here, there in zip(old, new)]
    assert sum(same) >= 0.8 * len(same)


def test_the_seventh_step_leads_home_on_the_dominant():
    assert semitones(6, 4, "minor") == 11 and semitones(6, 0, "minor") == 10
    assert semitones(-1, 4, "major") == -1 and semitones(7, 0, "minor") == 12


def test_notes_do_not_overlap_and_breathe_before_a_line():
    lines, chance = _verse(5)
    notes = notes_of(lines, tune(lines, VERSE, chance), 57, "major")
    assert all(at + beats <= later + 1e-9 for (_midi, at, beats), (_m, later, _b) in zip(notes, notes[1:]))
    starts = [row * COMMON.steps * 0.5 + line.steps[0] * 0.5 for row, line in enumerate(lines)][1:]
    for start in starts:
        end = max(at + beats for _midi, at, beats in notes if at < start)
        assert start - end >= 0.5 - 1e-9


# --- песня целиком ---


def test_a_song_has_two_verses_and_a_refrain_that_rises():
    form = new_form(SONG, SYLLABLES, 7)
    assert [part.kind for part in form.parts] == ["intro", "quiet", "loud", "build", "loud"]
    assert [part.bars for part in form.parts] == [2, 8, 8, 8, 8]
    first, last = form.parts[2], form.parts[4]
    assert [note[0] + 2 for note in first.melody] == [note[0] for note in last.melody]
    assert [word.text for word in first.words] == [word.text for word in last.words]
    assert form.parts[3].solo == "female" and form.lyric
    spoken = [word.text for part in form.parts[1:4] for word in part.words]
    assert len(spoken) == sum(len(SYLLABLES[line]) for line in SONG.lines)


@pytest.mark.parametrize("mood", ["major", "minor"])
@pytest.mark.parametrize("pace, low, high", [("slow", 82, 90), ("medium", 94, 104), ("fast", 110, 120)])
def test_mood_and_pace_come_from_the_words(mood, pace, low, high):
    for seed in range(4):
        form = new_form(SongText(VERSE_ONE, REFRAIN, VERSE_TWO, mood=mood, pace=pace), SYLLABLES, seed)
        notes = [midi for part in form.parts for midi, _at, _beats in part.melody]
        assert low <= form.bpm <= high and form.mode == mood
        assert max(notes) == 76  # выше женский голос кричит, и слов не слышно
        assert min(notes) >= 40


def test_the_same_seed_is_the_same_song_and_another_is_another():
    assert new_form(SONG, SYLLABLES, 7) == new_form(SONG, SYLLABLES, 7)
    tunes = {tuple(note[0] for note in new_form(SONG, SYLLABLES, seed).parts[2].melody) for seed in range(6)}
    assert len(tunes) == 6


# --- срок ---


def _length(form):
    """Сколько звучит песня, секунд: такты кусков и такт последнего аккорда."""
    return (sum(part.bars for part in form.parts) + 1) * form.per_bar * 60 / form.bpm


@pytest.mark.parametrize("pace, low, high", [("slow", 82, 90), ("medium", 94, 104), ("fast", 110, 120)])
def test_a_song_lasts_as_long_as_asked(pace, low, high):
    """Живьём 24.12: «на две минуты» — звучала 1:29: запись повторяли целыми проходами. Срок — в самой песне."""
    for seconds in range(30, 171, 10):
        form = new_form(replace(SONG, pace=pace), SYLLABLES, 7, seconds)
        assert abs(_length(form) - seconds) <= 1 and low <= form.bpm <= high, (seconds, form.bpm)


def test_a_length_chooses_the_pieces_and_not_the_tune():
    usual = new_form(SONG, SYLLABLES, 7).parts
    for seconds in range(30, 171, 10):
        parts = new_form(SONG, SYLLABLES, 7, seconds).parts
        known = {usual[1], usual[2], usual[3], usual[4]}
        whole = [part for part in parts if part.bars == 8 and part.words]
        halves = [part for part in parts[1:] if part.bars == 4]
        assert set(whole) <= known, seconds
        for half in halves:
            size = len(half.words)
            assert any(half.words in (part.words[:size], part.words[-size:]) for part in usual[1:]), seconds


def test_the_last_chord_is_home_whether_the_refrain_rose_or_not():
    """Мутация: тоника всегда на тон выше — короткая песня без поднятого припева кончается чужим аккордом."""
    tonics = {}
    for seconds in range(25, 171, 5):
        form = new_form(SONG, SYLLABLES, 7, seconds)
        tonics.setdefault(form.tonic, seconds)
        assert form.parts[-1].chords[-1][2][0] == form.tonic % 12, seconds
    assert len(tonics) == 2


def test_a_repeated_piece_is_sung_once():
    """Счёт голосов — самое долгое на плате: припев, который звучит трижды, поётся один раз."""
    long_plan, usual_plan = (sing_form(new_form(SONG, SYLLABLES, 7, seconds)) for seconds in (170, None))
    assert len(long_plan.voices) >= 1.5 * len(usual_plan.voices)
    assert len(plan_jobs(long_plan)) <= 1.25 * len(plan_jobs(usual_plan))


# --- партии ---


def _end(form):
    """Доля, на которой кончились слова и вступает последний аккорд."""
    return sum(part.bars for part in form.parts) * form.per_bar


def test_words_are_sung_by_the_soloist_and_the_doubles():
    form = new_form(SONG, SYLLABLES, 7)
    voices = [voice for voice in sing_form(form).voices if voice.at < _end(form)]
    worded = {voice.name.split("_", 1)[1] for voice in voices if any(sound.raw for *_note, sound in voice.clip.notes)}
    assert "solo" in worded and "double" in worded and not {name for name in worded if name.startswith(("bass", "pad"))}
    solo = [sound.text for voice in voices if voice.name.endswith("_solo") for *_note, sound in voice.clip.notes]
    assert solo == [item["text"] for line in (*VERSE_ONE, *REFRAIN, *VERSE_TWO, *REFRAIN) for item in SYLLABLES[line]]


@pytest.mark.parametrize("style", ["band", "guitars", "hall"])
def test_every_voice_stays_in_its_body(style):
    for seed in range(3):
        for voice in sing_form(new_form(SONG, SYLLABLES, seed), style).voices:
            if voice.group.startswith("amp"):  # «гитара» — рифф баса через перегруз, ей положено рычать внизу
                continue
            low, high = BASS_RANGE if voice.group == "bass" else BODIES[voice.clip.body]
            notes = [midi for midi, *_rest in voice.clip.notes]
            assert low <= min(notes) and max(notes) <= high, voice.name


@pytest.mark.parametrize("seed", range(6))
def test_the_pad_of_a_quiet_part_stays_out_of_the_way(seed):
    """Тоника формы — высота, а не ступень: аккорд под куплетом висел у самого верха голоса, на 71–81."""
    pads = {midi for voice in sing_form(new_form(SONG, SYLLABLES, seed)).voices
            if voice.name.startswith(("quiet", "build")) and voice.name.endswith("_pad")
            for midi, *_ in voice.clip.notes}
    assert pads and max(pads) <= 72


def test_the_choir_gives_way_to_the_words():
    """На полном миксе распознаватель речи не слышал ни одной строчки, пока хор не стал тише под солистом."""
    form = new_form(SONG, SYLLABLES, 7)
    loud, clear = sing_form(Form(**{**vars(form), "lyric": False})), sing_form(form)
    assert not loud.under_lead and clear.under_lead == WORDS_UNDER
    levels = {voice.name: voice.level_db for voice in loud.voices}
    raised_db = {voice.name: round(voice.level_db - levels[voice.name], 2) for voice in clear.voices}
    sung = [voice.name for voice in clear.voices if voice.at < _end(form)]
    solo = {raised_db[name] for name in sung if name.endswith("_solo")}
    assert len(solo) == 1 and min(solo) > 0
    assert max(raised_db[name] for name in sung if not name.endswith("_solo")) < 0
    assert {raised_db[name] for name in raised_db if name not in sung} == {0.0}  # последний аккорд без слов


def test_a_plan_without_words_has_nothing_to_give_way_to():
    fields = ChoirPlan.__dataclass_fields__
    assert fields["under_lead"].default == ()


# --- кусок ---


def test_a_raised_part_moves_notes_and_chords_together():
    part = Part("loud", 1, ((0.0, 4.0, (0, 4, 7)),), ((60, 0.0, 4.0),), bass=((40, 0.0, 4.0),), tune=((67, 0.0, 1.0),))
    higher = raised(part, 2)
    assert higher.melody == ((62, 0.0, 4.0),) and higher.chords == ((0.0, 4.0, (2, 6, 9)),)
    assert higher.bass == ((42, 0.0, 4.0),) and higher.tune == ((69, 0.0, 1.0),)


def test_the_bass_walks_through_a_long_chord():
    assert bass_line([(0.0, 1.0, (0, 4, 7))], 1.0) == [(36, 0.0, 1.0)]
    assert bass_line([(0.0, 2.0, (0, 4, 7))], 1.0) == [(36, 0.0, 1.0), (43, 1.0, 1.0)]
    walked = bass_line([(4.0, 4.0, (9, 0, 4))], 1.0)
    assert [midi for midi, _at, _beats in walked] == [45, 45, 40, 45]
    assert walked[0][1] == 4.0 and walked[-1][1] + walked[-1][2] == 8.0


def test_every_note_needs_its_syllable():
    part = Part("quiet", 1, ((0.0, 4.0, (0, 4, 7)),), ((60, 0.0, 2.0), (62, 2.0, 2.0)), (NAH,))
    with pytest.raises(ValueError, match="слогов 1, нот 2"):
        sing_form(Form(100.0, 4.0, 60, "major", (part,)))


def test_syllables_are_plain_data():
    syllable = syllables_of(engine("до́м"))[0]
    assert isinstance(syllable, Syllable) and syllable.sound.text == "дом"
