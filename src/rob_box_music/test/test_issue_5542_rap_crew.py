"""Рэп хором (rob_box_project#5542): кто читает, что подхватывают и встают ли голоса слог в слог."""

import json

import pytest

from rob_box_music.arrange.creatures import CREATURES, with_call
from rob_box_music.arrange.rap_crew import CREW, LEADERS, catch, crew_rap


def line(*words):
    """Строка слогами, как их отдаёт движок: ``"е но́т"`` — слово из двух слогов, ударный — со знаком."""
    items = []
    for word in words:
        parts = word.split()
        for index, text in enumerate(parts):
            stress = 1 if "\u0301" in text or len(parts) == 1 else 0
            items.append({"text": text, "onset": [], "nucleus": {"ipa": "a", "stress": stress}, "coda": [],
                          "wordEnd": index == len(parts) - 1, "phraseEnd": False})
    return items


VERSE = [line("е но́т", "на", "де́ ре ве"), line("гла зи́ ща", "как", "фо на́рь"), line("хо́ дит", "как", "но чно́й"),
         line("ди за́й нер", "вот")]
HOOK = [line("эй", "е но́т", "да ва́й"), line("вме́ сте", "с на́ ми", "по дпе ва́й")]


def by_line(plan, prefix):
    """Голоса строк: ``(кусок, строка)`` → голоса."""
    rows = {}
    for voice in plan.voices:
        if voice.name.startswith(prefix):
            rows.setdefault(tuple(voice.name.split("_")[1 if prefix == "crew" else 0:]), []).append(voice)
    return rows


@pytest.fixture(name="plan", scope="module")
def made():
    return crew_rap((VERSE, VERSE), HOOK, seed=3)


def test_verses_go_to_different_leaders_and_the_hook_returns_after_each(plan):
    leads = [voice for voice in plan.voices if voice.name.startswith("mc")]
    blocks = list(dict.fromkeys(voice.name.split("_")[0] for voice in leads))
    readers = [next(voice.clip.body for voice in leads if voice.name.startswith(f"{block}_")) for block in blocks]
    assert readers == [LEADERS[0], LEADERS[0], LEADERS[1], LEADERS[0]]
    lengths = [sum(voice.name.startswith(f"{block}_") for voice in leads) for block in blocks]
    assert lengths == [len(VERSE), len(HOOK), len(VERSE), len(HOOK)]


def test_crew_catches_the_last_word_of_a_verse_line_and_all_of_the_hook(plan):
    leads = {voice.name[2:]: voice for voice in plan.voices if voice.name.startswith("mc")}
    first_verse, first_hook = list(dict.fromkeys(name.split("_")[0] for name in leads))[:2]
    for name, lead in leads.items():
        block, _index = name.split("_")
        crew = [voice for voice in plan.voices if voice.name.startswith("crew") and voice.name.endswith(f"_{name}")]
        assert len(crew) == len(CREW)
        size = {len(voice.clip.notes) for voice in crew}
        if block == first_hook:
            assert size == {len(lead.clip.notes)}
        if block == first_verse:
            assert size == {len(lead.clip.notes) - catch(lead.clip)}
    assert any(catch(lead.clip) for name, lead in leads.items() if name.startswith(first_verse))


def test_every_voice_lands_on_the_same_syllables(plan):
    beat_s = 60.0 / plan.song.bpm
    leads = {voice.name[2:]: voice for voice in plan.voices if voice.name.startswith("mc")}
    for name, lead in leads.items():
        ends = [lead.at + note[1] for note in lead.clip.notes]
        for voice in plan.voices:
            if voice.name.startswith("crew") and voice.name.endswith(f"_{name}"):
                starts = [voice.at + note[1] for note in voice.clip.notes]
                late = [(start - end) * beat_s for start, end in zip(starts, ends[-len(starts):])]
                assert all(0 <= gap <= 0.03 for gap in late)


def test_the_last_words_alone_when_there_is_no_hook():
    plan = crew_rap((VERSE,), seed=3)
    leads = [voice for voice in plan.voices if voice.name.startswith("mc")]
    assert len(leads) == len(VERSE) + 2
    assert [note[3].text for note in leads[-1].clip.notes] == [item["text"] for item in VERSE[-1]]


def test_catch_takes_a_word_before_a_short_one(plan):
    clip = next(voice.clip for voice in plan.voices if voice.name.startswith("mc") and voice.name.endswith("_3"))
    ends = [json.loads(note[3].raw)["wordEnd"] for note in clip.notes]
    assert ends[-1] and catch(clip) == 0  # «дизайнер вот»: одного слога мало


def test_no_verses_no_rap():
    with pytest.raises(ValueError):
        crew_rap(())


@pytest.mark.parametrize("creature", CREATURES)
def test_a_beast_calls_only_while_nobody_reads(plan, creature):
    guest = with_call(plan, creature)
    calls = [voice for voice in guest.voices if voice.clip.body == creature]
    read = [(voice.at + at, voice.at + at + beats) for voice in plan.voices if voice.name.startswith(("mc", "crew"))
            for _midi, at, beats, _sound in voice.clip.notes]
    assert len(calls) >= 2 and calls[0].at < min(read)[0] and calls[-1].at > max(end for _start, end in read)
    for call in calls:
        for midi, at, beats, _sound in call.clip.notes:
            assert CREATURES[creature].low <= midi <= CREATURES[creature].high
            assert not any(start < call.at + at + beats and call.at + at < end for start, end in read)
    assert guest.voices[:len(plan.voices)] == plan.voices and guest.beats == plan.beats
