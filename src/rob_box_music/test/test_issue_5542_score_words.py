"""rob_box_project#5542: слова партитуры — слоги под нотами → звуки движка на нотах солиста.

Движок подставной: читает слово по маленькому словарю, как настоящий, — целиком и слогами; нет слова — не читает ничего.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from rob_box_music import material as mt
from rob_box_music.arrange import choir as ch
from rob_box_music.arrange import choir_parts as cp
from rob_box_music.arrange import score_words as sw
from rob_box_music.model import Key, PitchEvent

#: Слово → слоги «начало|гласная и ударение|конец».
DICTIONARY = {
    "silent": "s|aɪ1| l|ə0|nt", "night": "n|aɪ1|t", "holy": "h|oʊ1| l|i0|", "all": "|ɔ1|l", "is": "|ɪ1|z",
    "calm": "k|ɑ1|m", "bright": "bɹ|aɪ1|t", "heaven": "h|ɛ1| v|ə0|n", "our": "|aʊ1| |ɝ0|", "every": "|ɛ1| v|ɝ0| |i0|",
    "blessed": "bl|ɛ1|st", "bah": "b|ɑ1|", "zuzu": "z|u1| z|u0|", "bella": "b|ɛ1| l|ə0|", "ciao": "tʃ|aʊ1|",
    "зузу": "z|u1| z|u0|", "снег": "sn|e1|k", "утро": "|u1|t ɾ|o0|", "тёмный": "t|o1|m n|i0|j", "вдом": "vd|o1|m"}


def spell(text):
    """``chimera syllables``: слог на строку, у последнего слога слова — ``wordEnd``."""
    out = []
    for word in text.split():
        parts = DICTIONARY.get(word, "").split()
        for index, part in enumerate(parts):
            onset, vowel, coda = part.split("|")
            size = len(word) // len(parts)
            out.append({"text": word[index * size:None if index + 1 == len(parts) else (index + 1) * size],
                        "onset": [{"ipa": sound, "stress": 0} for sound in onset],
                        "nucleus": {"ipa": vowel[:-1], "stress": int(vowel[-1])},
                        "coda": [{"ipa": sound, "stress": 0} for sound in coda],
                        "wordEnd": index + 1 == len(parts), "phraseEnd": False})
    return out


def lyric(text: str, start: float = 0.0, step: float = 1.0):
    """«Si-lent night»: слог на ноту через ``step`` долей."""
    syllables = [(part, last) for word in text.split()
                 for part, last in zip(word.split("-"), [False] * word.count("-") + [True])]
    return tuple((start + index * step, part, last) for index, (part, last) in enumerate(syllables))


def song_with(*verses, beats=16, step=1.0, **over) -> ch.ChoirSong:
    """Песня, где солист поёт ``beats`` долей ровными нотами, со словами ``verses``."""
    lead = tuple((64 + index % 5, index * step, step) for index in range(int(beats / step)))
    chords = tuple((bar * 4.0, 4.0, (0, 4, 7)) for bar in range(int(beats / 4)))
    bass = tuple((36, bar * 4.0, 4.0) for bar in range(int(beats / 4)))
    return ch.ChoirSong(120.0, 4.0, 0, "major", lead, bass, (), chords, lead=lead, lyrics=verses, **over)


def said(song, verse=0):
    """Доля → «начало|гласная|конец» того, что солист поёт на ней."""
    out = {}
    for at, sound in song.words[verse]:
        part = json.loads(sound.raw)
        out[at] = "|".join(("".join(p["ipa"] for p in part["onset"]), part["nucleus"]["ipa"],
                            "".join(p["ipa"] for p in part["coda"])))
    return out


ENGLISH = "all is calm all is bright"  # строка, по которой видно английский


def test_a_word_is_read_whole_and_sung_by_syllables():
    """«Si» и «lent» порознь движок прочёл бы «си лент»."""
    song = sw.worded(song_with(lyric(f"Si-lent night. Ho-ly night, {ENGLISH}")), spell)
    assert [said(song)[at] for at in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0)] == [
        "s|aɪ|", "l|ə|nt", "n|aɪ|t", "h|oʊ|", "l|i|", "n|aɪ|t"]


def test_a_note_without_a_syllable_holds_the_vowel_of_the_last_one():
    """«Ni-i-ight»: согласные начала — на первой ноте, конца и второй звук дифтонга — на последней."""
    verse = (*lyric("night", 0.0), *lyric(ENGLISH, 3.0))
    song = sw.worded(song_with(verse), spell)
    assert [said(song)[at] for at in (0.0, 1.0, 2.0)] == ["n|a|", "|a|", "|aɪ|t"]


def test_a_breath_ends_the_syllable():
    verse = (*lyric("night", 0.0), *lyric(ENGLISH, 3.0))
    song = song_with(verse)
    rest = tuple(note for note in song.lead if note[1] != 1.0)
    assert set(said(sw.worded(replace(song, lead=rest), spell))) == {0.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, *range(9, 16)}


@pytest.mark.parametrize("notes, sung", [(sw.LAST_HELD, sw.LAST_HELD), (sw.LAST_HELD + 1, 1), (40, 1)])
def test_the_last_word_is_not_held_through_the_solo_of_an_instrument(notes, sung):
    """«Лесник»: слова кончились, а партию дальше играет гитара — голос тянул на ней «э-э-э» до конца песни."""
    verse = lyric(ENGLISH)
    start = float(len(verse) - 1)  # «bright» — на своей ноте и на всех, что за ней
    song = sw.worded(song_with(verse, beats=len(verse) - 1 + notes), spell)
    assert len([at for at in said(song) if at >= start]) == sung


@pytest.mark.parametrize("rest, sung", [(sw.HELD_LONGEST, sw.HELD_LONGEST + 1), (sw.HELD_LONGEST + 1, 1)])
def test_a_solo_between_the_verses_is_not_a_long_vowel(rest, sung):
    """«Enter Sandman»: «off to never-never land» и сорок восемь долей гитары до следующей строки."""
    ends = rest + 1
    verse = (*lyric("night"), *lyric(ENGLISH, ends))
    song = sw.worded(song_with(verse, beats=ends + 8), spell)
    assert len([at for at in said(song) if at < ends]) == sung


@pytest.mark.parametrize("text, sung", [
    ("our", ["|aʊ|ɹ"]),  # у словаря два слога, у автора нота
    ("heav'n", ["h|ɛ|vn"]),
    ("ev-'ry", ["|ɛ|vɹ", "|i|"]),
    ("bless-ed", ["bl|ɛ|", "|ɛ|st"]),  # у автора слогов больше
    ("ba", ["b|ɑ|"]),  # «ba» для движка — буквы «би-эй»
])
def test_a_word_has_as_many_syllables_as_the_author_gave_it_notes(text, sung):
    count = text.count("-") + 1
    song = sw.worded(song_with((*lyric(text), *lyric(ENGLISH, float(count)))), spell)
    assert [said(song)[float(at)] for at in range(count)] == sung


def test_a_word_the_engine_cannot_read_leaves_its_notes_to_the_style():
    """«Hmm» — ни одной гласной: слово пропущено, соседние на своих местах."""
    song = sw.worded(song_with(lyric(f"night hmm {ENGLISH}")), spell)
    assert 1.0 not in said(song) and said(song)[0.0] == "n|aɪ|t" and said(song)[2.0] == "|ɔ|l"


def test_russian_words_are_read_by_their_letters():
    """Предлог слитно, «ё» на месте, а «р» — трелью: одиночный удар языка в пении не слышен."""
    song = sw.worded(song_with(lyric("Тем-ный снег ут-ро в.дом")), spell)
    assert [said(song)[float(at)] for at in range(6)] == ["t|o|m", "n|i|j", "sn|e|k", "|u|t", "r|o|", "vd|o|m"]


def test_a_preposition_on_its_own_note_does_not_break_its_neighbours():
    """«В | день»: движок склеил бы предлог со следующим словом, а в общем чтении — с меткой."""
    song = sw.worded(song_with(lyric("снег в снег к ут-ро")), spell)
    assert {at: sound for at, sound in said(song).items() if at < 5.0} == {
        0.0: "sn|e|k", 2.0: "sn|e|k", 4.0: "|u|t"}


def test_verses_in_two_languages_are_both_sung():
    song = sw.worded(song_with(lyric("снег " * 9), lyric(ENGLISH), lyric("bel-la ciao")), spell)
    assert [said(song, verse)[0.0] for verse in range(len(song.words))] == ["sn|e|k", "|ɔ|l"]


@pytest.mark.parametrize("text", ["O bel-la ciao bel-la ciao bel-la ciao ciao ciao", "Ој ут-ро", ""])
def test_words_in_an_unknown_language_are_not_sung(text):
    song = song_with(lyric(text)) if text else song_with()
    assert sw.worded(song, spell) is song


def test_every_pass_of_a_short_song_takes_the_next_verse():
    song = sw.worded(song_with(lyric(f"si-lent {ENGLISH}"), lyric(f"ho-ly {ENGLISH}"), beats=8), spell)
    plan = cp.arrange_choir(song)
    solo = [voice for voice in plan.voices if voice.group == "lead" and not voice.name.startswith("final")]
    first = [json.loads(voice.clip.notes[0][3].raw)["onset"][0]["ipa"] for voice in solo]
    assert first == ["s", "h", "s"][:len(first)] and len(first) > 1


def test_the_soloist_and_the_doubles_sing_the_words_and_the_others_give_way():
    song = sw.worded(song_with(lyric(ENGLISH, 32.0), beats=64), spell)
    plan = cp.arrange_choir(song)
    lead = {round(voice.at + note[1], 4): note[3] for voice in plan.voices if voice.group == "lead"
            and not voice.name.startswith("final") for note in voice.clip.notes}
    assert all(bool(lead[at].raw) == (32.0 <= at < 38.0) for at in lead)
    assert plan.under_lead == cp.WORDS_UNDER and not cp.arrange_choir(replace(song, words=())).under_lead


def test_the_guitars_of_a_rock_choir_give_way_to_the_words_too():
    """«Enter Sandman»: распознаватель речи не слышал за перегрузом ни слова из четырнадцати, теперь — восемь."""
    song = sw.worded(song_with(lyric(f"{ENGLISH} " * 6), beats=64), spell)
    loud, quiet = (
        {voice.name: voice.level_db for voice in cp.arrange_choir(one, style="guitars").voices
         if voice.group.startswith("amp") and not voice.name.startswith("final")}
        for one in (replace(song, words=()), song))
    assert loud and {name: loud[name] - level for name, level in quiet.items()} == {name: 5.0 for name in loud}
    assert {"amp", "guitar_voice"} <= dict(cp.arrange_choir(song, style="guitars").under_lead).keys()


def test_words_move_with_the_song_when_it_starts_later():
    song = sw.worded(song_with(lyric(ENGLISH, 8.0)), spell)
    assert [at for at, _sound in cp.from_bar(song, 2).words[0]][:3] == [0.0, 1.0, 2.0]


# ── слова из материала ──────────────────────────────────────────────────────────────────────────────────────────

def score(**over) -> mt.ScoreMaterial:
    melody = tuple(PitchEvent(60 + tone, float(at), 1.0, 2) for at, tone in enumerate((0, 4, 7, 12, 9, 5, 7, 4)))
    base = mt.ScoreMaterial(
        material_id="local:words", title="Синтетика", composer="test", source="synthetic", license="PD", meter=(4, 4),
        bpm=96, key=Key(0, "major"), melody=melody, bass=tuple(PitchEvent(36, at * 4.0, 4.0, 3) for at in range(2)))
    return replace(base, **over)


def test_the_words_come_from_the_line_that_leads():
    line = mt.SungPart("part:0", "Voice", (PitchEvent(55, -1.0, 1.0, 1), *score().melody),
                       verses=(((0, "Oh", True), (1, "si", False), (2, "lent", True)),))
    song = ch.song_of_score(score(sung=(line,)))
    assert song.lyrics == (((-1.0, "Oh", True), (0.0, "si", False), (1.0, "lent", True)),)
    assert ch.song_of_score(score()).lyrics == ()


def part_of(number, step, *verses):
    """Партия хора: мелодия на ``step`` полутонов ниже, с теми же длительностями."""
    events = tuple(replace(event, midi=event.midi - step) for event in score().melody)
    return mt.SungPart(f"part:{number}", "Voice", events, verses=verses)


def test_the_words_written_under_another_voice_are_sung_by_the_soloist():
    """«Silent night» на хор: слова стоят один раз, под альтом, а тему ведёт сопрано."""
    verse = tuple((note, word, True) for note, word in enumerate("all is calm all is bright".split()))
    song = ch.song_of_score(score(sung=(part_of(0, 0), part_of(1, 5, verse))))
    assert [note[0] for note in song.lead] == [event.midi for event in score().melody]
    assert song.lyrics == (tuple((float(note), word, True) for note, word, _end in verse),)
    assert said(sw.worded(song, spell))[2.0] == "k|ɑ|m"


RIFF = (0, 0, 12, 7, 5, 5, 17, 12, 7, 7, 19, 14, 0, 0, 12, 7)
VERSE = "all is calm all is bright all is calm all is bright all is calm all".split()


@pytest.mark.parametrize("words, leads", [(VERSE, "singer"), (["la"] * 15, "riff"), ([], "riff")])
def test_the_singer_with_words_leads_even_when_the_ringtone_is_the_riff(words, leads):
    """«Stand By Me» узнают по басу, а хором ждут «When the night has come»; петь нечего — ведёт то, что узнают."""
    names = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
    ringtone = "riff:d=4,o=5,b=120:" + ",".join(f"{names[step % 12]}{4 + step // 12}" for step in RIFF)
    riff = tuple(PitchEvent(48 + step, float(at), 1.0, 2) for at, step in enumerate(RIFF))
    tune = tuple(PitchEvent(67 + step, float(at), 1.0, 2) for at, step in enumerate((0, 2, 4, 2, 0, -1, 0, 2) * 2))
    verses = (tuple((note, word, True) for note, word in enumerate(words)),) if words else ()
    singer = mt.SungPart("part:0", "Voice", tune, verses=verses)
    band = score(melody=tune, bass=riff, sung=(singer,), voices=(mt.PartVoice("part:1", riff),))
    lead, _bar = ch.lead_voice(band, (ringtone,))
    assert lead == {"singer": tune, "riff": riff}[leads]


def test_a_descant_that_only_enters_once_does_not_lead_the_song():
    """«When You Believe»: верхняя линия поёт пару тактов, а песню со словами — следующая."""
    tune = tuple(PitchEvent(60 + step, float(at), 1.0, 2) for at, step in enumerate((0, 2, 4, 2, 0, -1, 0, 2) * 4))
    verse = tuple((note, word, True) for note, word in enumerate((VERSE * 3)[:32]))
    descant = mt.SungPart("part:0", "Descant", tuple(replace(event, midi=event.midi + 12) for event in tune[:4]))
    singer = mt.SungPart("part:1", "Voice", tune, verses=(verse,))
    lead, _bar = ch.lead_voice(score(melody=tune, sung=(descant, singer)))
    assert lead == tune


def test_the_words_of_a_voice_with_its_own_rhythm_stay_with_it():
    late = tuple(replace(event, beat=event.beat + 0.5) for event in score().melody)
    own = replace(part_of(1, 5, ((0, "all", True), (1, "is", True))), events=late)
    assert ch.song_of_score(score(sung=(part_of(0, 0), own))).lyrics == ()


def test_a_song_for_one_voice_keeps_its_words():
    """Бас повторяет мелодию — голос один, и это он поёт слова."""
    line = mt.SungPart("part:0", "Voice", score().melody, verses=(((0, "Oh", True),),))
    song = ch.song_of_score(score(bass=score().melody, sung=(line,)))
    assert song.lyrics and [note[0] for note in song.lead] == [event.midi for event in score().melody]
    half = ch.song_of_score(score(bass=score().melody, sung=(replace(line, events=line.events[:3]),)))
    assert (half.lead, half.lyrics) == ((), ())  # у певца только начало — мелодия вся, и слов под ней нет
