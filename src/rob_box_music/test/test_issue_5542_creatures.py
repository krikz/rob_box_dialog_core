"""Звери в хоре (rob_box_project#5542): кто солирует, где заходит гость и что получает движок."""

import json

import pytest

from rob_box_music.arrange.choir import DUM, LA, OOH, Beat, ChoirPlan, ChoirSong, Clip, Sound, Voice
from rob_box_music.arrange.creatures import CREATURES, SOLO_DB, ZOO, led_by, with_guest
from rob_box_music.render.chimera import VOICE_LEAD_S, clip_job
from rob_box_music.render.creatures import TRUNK_HZ, creature_score, hertz, recorded

WORD = Sound("ка", raw='{"text": "ка"}')
TUNE = ((64, 0.0, 1.0), (67, 1.0, 1.0), (69, 2.0, 0.5), (67, 2.5, 0.5), (64, 3.0, 1.0))


def clip(body, notes, sound, step=0):
    return Clip(body, tuple((midi + step, at, beats, sound) for midi, at, beats in notes))


def plan(words=WORD):
    """Вступление без слов и куплет: солист, его дубль, подпевка и бас."""
    voices = (
        Voice("intro0_female", clip("female", TUNE, LA), 0.0, "voices", 0.0, 0.25),
        Voice("intro0_male", clip("male", TUNE, LA, -4), 0.0, "voices", -3.0, -0.35),
        Voice("intro0_bass", clip("male", ((40, 0.0, 4.0),), DUM), 0.0, "bass", -4.0),
        Voice("loud1_solo", clip("female", TUNE, words), 4.0, "lead", 2.0),
        Voice("loud1_double", clip("male", TUNE, words, -12), 4.0, "voices", -7.0),
        Voice("loud1_pad", clip("female", ((60, 0.0, 4.0),), OOH), 4.0, "voices", -13.0),
        Voice("loud1_bass", clip("male", ((40, 0.0, 2.0), (45, 2.0, 2.0)), DUM), 4.0, "bass", 0.0),
        Voice("final_solo", clip("female", ((64, 0.0, 4.0),), LA), 8.0, "lead", 0.0),
    )
    song = ChoirSong(120.0, 4.0, 4, "minor", TUNE)
    return ChoirPlan(song, 2, voices, (Beat("kit", 0, "B . . .", 4),), under_lead=(("bass", 12.0),))


def bodies(made):
    return {voice.name: voice.clip.body for voice in made.voices}


@pytest.mark.parametrize("creature", CREATURES)
def test_creature_takes_every_solo_in_its_own_range_and_the_doubles_leave(creature):
    made, kind = led_by(plan(), creature), CREATURES[creature]
    sung = bodies(made)
    assert sung["loud1_solo"] == sung["final_solo"] == creature
    assert "loud1_double" not in sung and sung["loud1_pad"] == "female" and made.under_lead == ()
    assert ("loud1_bass" in sung) is not kind.bass  # бас хора мешал бы тому, кто поёт внизу
    for voice in made.voices:
        if voice.clip.body == creature:
            assert all(kind.low <= note[0] <= kind.high for note in voice.clip.notes)
    solo = next(voice for voice in made.voices if voice.name == "loud1_solo")
    assert solo.level_db == SOLO_DB + kind.level_db  # в плане солист тише
    assert [(note[0] - TUNE[0][0]) % 12 for note in solo.clip.notes] == [(note[0] - TUNE[0][0]) % 12 for note in TUNE]


def test_zoo_gives_every_part_to_its_beast():
    sung = bodies(led_by(plan(), ZOO))
    assert (sung["loud1_solo"], sung["loud1_double"], sung["loud1_bass"]) == ("songbird", "seal", "alligator")


def test_guest_sings_only_where_there_are_no_words():
    before, made = bodies(plan()), bodies(with_guest(plan(), "elephant"))
    assert made == {**before, "intro0_female": "elephant"}
    assert with_guest(plan(), "elephant").under_lead == plan().under_lead


def test_guest_of_a_wordless_song_takes_every_other_part():
    made = bodies(with_guest(plan(LA), "seal"))
    assert made["loud1_solo"] == "seal" and made["intro0_female"] == "female" and "loud1_double" not in made


#: Пределы ручек движка (``chimera/src/creatures``): за ними он обрезает, и нота вышла бы мимо.
LIMITS = {"songbird": (400, 9000), "seal": (40, 6000), "alligator": (12, 120)}


@pytest.mark.parametrize("creature", CREATURES)
def test_score_breathes_once_per_note_and_ends_after_the_last(creature):
    voice = next(voice for voice in led_by(plan(), creature).voices if voice.name == "loud1_solo")
    order, speed = creature_score(voice.clip, 0.5, VOICE_LEAD_S)
    score = json.loads(order)
    events = score["events"]
    times = [event["t"] for event in events]
    gates = [event["set"]["gate"] for event in events if "gate" in event["set"]]
    assert times == sorted(times) and times[-1] < score["seconds"] and score["creature"] == creature
    assert gates == [0.0, *(1.0, 0.0) * len(TUNE)]
    if creature in LIMITS:
        low, high = LIMITS[creature]
        assert all(low <= event["set"]["pitch"] <= high for event in events if "pitch" in event["set"])


def test_elephant_plays_notes_by_the_speed_of_its_record():
    voice = next(voice for voice in led_by(plan(), "elephant").voices if voice.name == "loud1_solo")
    job = clip_job(voice.clip, 120.0)
    assert job.kind == "creature-score" and job.command()[:3] == ("render", "creature-score", f"{job.key}.json")
    assert [round(rate * TRUNK_HZ, 3) for _begin, rate in job.speed] == [
        round(hertz(note[0]), 3) for note in voice.clip.notes]
    assert all(rate < 1 for _begin, rate in job.speed)  # быстрее записи играть нельзя: верх завернулся бы
    starts = [event["t"] for event in json.loads(job.spec)["events"] if event["set"].get("gate") == 1.0]
    heard = [recorded(VOICE_LEAD_S + note[1] * 0.5, job.speed) for note in voice.clip.notes]
    assert starts == pytest.approx(heard, abs=2e-4)


def test_small_alligator_is_written_lower_and_slower():
    voice = next(voice for voice in led_by(plan(), "alligator").voices if voice.name == "loud1_solo")
    size = 2 ** (voice.clip.tint / 12)
    events = json.loads(creature_score(voice.clip, 0.5, VOICE_LEAD_S)[0])["events"]
    first = next(event for event in events if event["set"].get("gate") == 1.0)
    assert first["t"] == pytest.approx(VOICE_LEAD_S / size, abs=1e-3)
    assert first["set"]["pitch"] == pytest.approx(hertz(voice.clip.notes[0][0]) * size, abs=1e-3)
