"""ADR-0154 PR-1: ``ScoreMaterial`` — валидатор, JSON-круг и отказы с причиной."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from rob_box_music import material as mt
from rob_box_music.model import Key, PitchEvent


def make_material(**over) -> mt.ScoreMaterial:
    """Синтетический материал (наш, не чужая партитура): 8 тактов 4/4, до мажор."""
    melody = tuple(PitchEvent(m, i * 1.0, 1.0, 3 if i % 4 == 0 else 2)
                   for i, m in enumerate([60, 62, 64, 65, 67, 65, 64, 62] * 4))
    base = mt.ScoreMaterial(
        material_id="local:ab12cd34", title="Синтетика", composer="test", source="synthetic", license="PD",
        meter=(4, 4), bpm=120, key=Key(0, "major"), melody=melody,
        chords=(mt.ChordSpan(0.0, 4.0, 0, "maj", 0), mt.ChordSpan(4.0, 4.0, 7, "maj", 4),
                mt.ChordSpan(8.0, 4.0, 1, "other", None)),
        bass=(PitchEvent(36, 0.0, 2.0, 3), PitchEvent(43, 4.0, 2.0, 3)),
        phrases=(mt.Phrase(0, 4, "new", 2), mt.Phrase(4, 4, "repeat", 2)),
        sections=(mt.ScoreSection("theme", 0, 4, "text"),),
        stats=mt.MaterialStats(rating=4.5, n_views=10, complexity=2, key_fit=0.97, unique_bar_share=0.5,
                               textures={"sustained": 0.5, "broken": 0.25}))
    return replace(base, **over)


def test_valid_material_passes():
    mt.validate_material(make_material())


def test_json_round_trip_is_lossless_and_deterministic():
    m = make_material()
    text = mt.to_json(m)
    back = mt.from_json(text)
    assert back == m
    assert mt.to_json(back) == text
    assert json.loads(text)["schema"] == mt.SCHEMA_VERSION


def test_json_round_trip_of_minimal_material():
    m = make_material(chords=(), bass=(), phrases=(), sections=(), stats=mt.MaterialStats(), bpm=None)
    assert mt.from_json(mt.to_json(m)) == m


@pytest.mark.parametrize("over, path, fragment", [
    ({"license": "unknown"}, "license", "не позволяет"),
    ({"license": ""}, "license", "не позволяет"),
    ({"license": "license_conflict"}, "license", "не позволяет"),
    ({"material_id": "xx:1"}, "material_id", "pdmx"),
    ({"material_id": "local:a b"}, "material_id", "pdmx"),
    ({"title": "  "}, "title", "пустое"),
    ({"meter": (3, 3)}, "meter", "степень двойки"),
    ({"meter": (0, 4)}, "meter", "числитель"),
    ({"bpm": 5}, "bpm", "вне"),
    ({"key": Key(12, "major")}, "key", "knowledge.SCALES"),
    ({"key": Key(0, "wonky")}, "key", "knowledge.SCALES"),
    ({"melody": ()}, "melody", "пустая"),
    ({"melody": (PitchEvent(60, 1.0, 1.0), PitchEvent(62, 1.0, 1.0))}, "melody[1].beat", "по возрастанию"),
    ({"melody": (PitchEvent(130, 0.0, 1.0),)}, "melody[0].midi", "вне 0..127"),
    ({"melody": (PitchEvent(60, 0.0, 0.0),)}, "melody[0]", "dur > 0"),
    ({"bass": (PitchEvent(40, 2.0, 1.0), PitchEvent(40, 1.0, 1.0))}, "bass[1].beat", "по возрастанию"),
    ({"chords": (mt.ChordSpan(0.0, 4.0, 12, "maj"),)}, "chords[0].root_pc", "вне 0..11"),
    ({"chords": (mt.ChordSpan(0.0, 4.0, 0, "weird"),)}, "chords[0].quality", "не из"),
    ({"chords": (mt.ChordSpan(0.0, 4.0, 0, "maj", 7),)}, "chords[0].degree", "0..6"),
    ({"chords": (mt.ChordSpan(0.0, 4.0, 0, "maj"), mt.ChordSpan(2.0, 4.0, 5, "min"))}, "chords[1]", "не по порядку"),
    ({"phrases": (mt.Phrase(0, 4, "new", 0),)}, "phrases[0].repeats", "≥ 1"),
    ({"phrases": (mt.Phrase(0, 4, "mirror", 1),)}, "phrases[0].relation", "не из"),
    ({"phrases": (mt.Phrase(4, 4, "new"), mt.Phrase(0, 4, "new"))}, "phrases[1].bar", "раньше"),
    ({"sections": (mt.ScoreSection("", 0, 4, "text"),)}, "sections[0].name", "пустое"),
    ({"sections": (mt.ScoreSection("a", 0, 4, "guess"),)}, "sections[0].origin", "не из"),
    ({"stats": mt.MaterialStats(key_fit=1.5)}, "stats.key_fit", "вне 0..1"),
    ({"stats": mt.MaterialStats(textures={"x": -0.1})}, "stats.textures", "вне 0..1"),
])
def test_validator_refuses_with_path_and_reason(over, path, fragment):
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(**over))
    assert err.value.path == path
    assert fragment in err.value.reason


def test_to_json_refuses_invalid_material():
    with pytest.raises(mt.MaterialError):
        mt.to_json(make_material(license="unknown"))


def _dict():
    return json.loads(mt.to_json(make_material()))


@pytest.mark.parametrize("mutate, path", [
    (lambda d: d.update(schema=99), "schema"),
    (lambda d: d.pop("melody"), "melody"),
    (lambda d: d.update(melody=[[60, 0.0, 1.0]]), "melody[0]"),
    (lambda d: d.update(title=5), "title"),
    (lambda d: d["key"].pop("mode"), "key.mode"),
    (lambda d: d.update(chords=[["x", 4.0, 0, "maj", 0]]), ""),
    (lambda d: d.update(license="unknown"), "license"),
])
def test_from_dict_refuses_broken_input_with_path(mutate, path):
    data = _dict()
    mutate(data)
    with pytest.raises(mt.MaterialError) as err:
        mt.from_dict(data)
    assert err.value.path == path


def test_from_json_refuses_non_json_and_non_object():
    with pytest.raises(mt.MaterialError, match="не JSON"):
        mt.from_json("{oops")
    with pytest.raises(mt.MaterialError, match="ожидается объект"):
        mt.from_json("[1, 2]")


def test_bar_beats():
    assert mt.bar_beats((4, 4)) == 4.0
    assert mt.bar_beats((3, 4)) == 3.0
    assert mt.bar_beats((6, 8)) == 3.0
    assert mt.bar_beats((2, 2)) == 4.0


# ── голоса партий (#3526) ──────────────────────────────────────────────────────────────────────────────────────

PART = mt.PartVoice("part:1", (PitchEvent(55, 0.0, 1.0), PitchEvent(57, 1.0, 1.0), PitchEvent(59, 2.0, 2.0)))


def test_part_voices_round_trip_through_json():
    m = make_material(voices=(PART,))
    text = mt.to_json(m)
    assert json.loads(text)["voices"] == [["part:1", [[55, 0.0, 1.0, 0], [57, 1.0, 1.0, 0], [59, 2.0, 2.0, 0]]]]
    back = mt.from_json(text)
    assert back == m and mt.to_json(back) == text


def test_material_without_part_voices_keeps_its_json_bytes():
    """Материал без голосов партий — тот же JSON, что до #3526: поля ``voices`` в нём нет, пак не меняется."""
    text = mt.to_json(make_material())
    assert "voices" not in json.loads(text)
    assert mt.from_json(text).voices == ()


@pytest.mark.parametrize("voices, path, fragment", [
    ((mt.PartVoice("melody", PART.events),), "voices[0].name", "не"),
    ((mt.PartVoice("", PART.events),), "voices[0].name", "непустое"),
    ((PART, PART), "voices[1].name", "повторяется"),
    ((mt.PartVoice("part:2", ()),), "voices[0].events", "пустой"),
    ((mt.PartVoice("part:2", (PitchEvent(60, 1.0, 1.0), PitchEvent(62, 1.0, 1.0))),), "voices[0].events[1].beat",
     "по возрастанию"),
])
def test_part_voices_are_validated_with_path_and_reason(voices, path, fragment):
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(voices=voices))
    assert err.value.path == path
    assert fragment in err.value.reason


def test_part_voices_with_broken_shape_are_refused_on_read():
    data = json.loads(mt.to_json(make_material(voices=(PART,))))
    data["voices"][0][1][0] = [55, 0.0, 1.0]
    with pytest.raises(mt.MaterialError) as err:
        mt.from_dict(data)
    assert err.value.path == "voices[0].events[0]"


# ── поющие линии (#5542) ───────────────────────────────────────────────────────────────────────────────────────

SUNG = mt.SungPart("part:0", "Soprano",
                   (PitchEvent(67, 0.0, 1.0, 3), PitchEvent(69, 1.0, 1.0), PitchEvent(71, 2.0, 2.0)),
                   verses=(((0, "La", False), (2, "cri", True)), ((0, "Do", False), (2, "na", True))),
                   marks=((0.0, "p"), (1.0, "<"), (2.0, "|"), (2.0, "f")))


def test_sung_parts_round_trip_through_json():
    m = make_material(sung=(SUNG, replace(SUNG, name="part:1.1", title="", verses=(), marks=())))
    text = mt.to_json(m)
    assert json.loads(text)["sung"][0] == [
        "part:0", "Soprano", [[67, 0.0, 1.0, 3], [69, 1.0, 1.0, 0], [71, 2.0, 2.0, 0]],
        [[[0, "La", 0], [2, "cri", 1]], [[0, "Do", 0], [2, "na", 1]]],
        [[0.0, "p"], [1.0, "<"], [2.0, "|"], [2.0, "f"]]]
    back = mt.from_json(text)
    assert back == m and mt.to_json(back) == text


def test_sung_part_starts_with_its_pickup_before_the_first_bar():
    line = replace(SUNG, events=(PitchEvent(64, -1.0, 1.0, 2), *SUNG.events), verses=(((0, "Ой", True),),),
                   marks=((-1.0, "mf"),))
    m = make_material(sung=(line,))
    assert mt.from_json(mt.to_json(m)) == m
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(melody=(PitchEvent(64, -1.0, 1.0),)))
    assert err.value.path == "melody[0]"


PICKUP = mt.PartVoice("melody", (PitchEvent(64, -1.0, 0.75, 2), PitchEvent(64, -0.25, 0.25, 1)))


def test_pickup_of_every_voice_round_trips_through_json():
    m = make_material(voices=(PART,), pickup=(PICKUP, replace(PICKUP, name=PART.name)))
    text = mt.to_json(m)
    notes = [[64, -1.0, 0.75, 2], [64, -0.25, 0.25, 1]]
    assert json.loads(text)["pickup"] == [["melody", notes], [PART.name, notes]]
    assert mt.from_json(text) == m
    plain = mt.to_json(make_material())
    assert "pickup" not in json.loads(plain) and mt.from_json(plain).pickup == ()


@pytest.mark.parametrize("name, events, path, fragment", [
    ("part:77", PICKUP.events, "pickup[0].name", "голоса партии"),
    ("melody", (), "pickup[0].events", "пустой"),
    ("melody", (PitchEvent(64, 0.0, 1.0),), "pickup[0].events", "до первого такта"),
    ("melody", (PitchEvent(64, -4.5, 1.0),), "pickup[0].events[0]", "beat ≥ -4"),
    ("melody", (PitchEvent(64, -1.0, 0.5), PitchEvent(65, -1.0, 0.5)), "pickup[0].events[1].beat", "по возрастанию"),
    ("melody", (PitchEvent(200, -1.0, 0.5),), "pickup[0].events[0].midi", "вне 0..127"),
])
def test_pickup_is_validated_with_path_and_reason(name, events, path, fragment):
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(pickup=(mt.PartVoice(name, events),)))
    assert err.value.path == path and fragment in err.value.reason


def test_a_voice_has_one_pickup():
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(pickup=(PICKUP, PICKUP)))
    assert (err.value.path, "у каждого один" in err.value.reason) == ("pickup[1].name", True)


def test_material_without_sung_parts_keeps_its_json_bytes():
    text = mt.to_json(make_material())
    assert "sung" not in json.loads(text)
    assert mt.from_json(text).sung == ()


@pytest.mark.parametrize("over, path, fragment", [
    ({"name": " "}, "sung[0].name", "непустое"),
    ({"title": None}, "sung[0].title", "строка"),
    ({"events": ()}, "sung[0].events", "пустая"),
    ({"events": (PitchEvent(60, 1.0, 1.0), PitchEvent(62, 1.0, 1.0))}, "sung[0].events[1].beat", "по возрастанию"),
    ({"events": (PitchEvent(60, -5.0, 1.0),)}, "sung[0].events[0]", "beat ≥ -4"),
    ({"verses": (((3, "a", True),),)}, "sung[0].verses[0]", "меньше 3"),
    ({"verses": (((1, "a", True), (1, "b", True)),)}, "sung[0].verses[0]", "по возрастанию"),
    ({"verses": (((0, "a", True),), ((0, " ", True),))}, "sung[0].verses[1]", "непустой слог"),
    ({"verses": (((0, "a", 1),),)}, "sung[0].verses[0]", "True/False"),
    ({"verses": ((),)}, "sung[0].verses[0]", "без слов"),
    ({"marks": ((0.0, "громко"),)}, "sung[0].marks", "из"),
    ({"marks": ((2.0, "p"), (1.0, "f"))}, "sung[0].marks", "по возрастанию"),
])
def test_sung_parts_are_validated_with_path_and_reason(over, path, fragment):
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(sung=(replace(SUNG, **over),)))
    assert err.value.path == path
    assert fragment in err.value.reason


def test_two_sung_parts_need_different_names():
    with pytest.raises(mt.MaterialError) as err:
        mt.validate_material(make_material(sung=(SUNG, SUNG)))
    assert err.value.path == "sung[1].name"


@pytest.mark.parametrize("where, path", [((2, 0), "sung[0].events[0]"), ((3, 1, 0), "sung[0].verses[1][0]"),
                                         ((4, 0), "sung[0].marks[0]")])
def test_sung_parts_with_broken_shape_are_refused_on_read(where, path):
    data = json.loads(mt.to_json(make_material(sung=(SUNG,))))
    *way, row = where
    rows = data["sung"][0]
    for step in way:
        rows = rows[step]
    rows[row] = [1]
    with pytest.raises(mt.MaterialError) as err:
        mt.from_dict(data)
    assert err.value.path == path
