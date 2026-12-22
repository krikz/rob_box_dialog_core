"""Контракт ``/voice/music/code`` (rob_box_project#6949 Ж4): лайвкод-карточка играющего трека для мостика и шлема."""

import json

from rob_box_dialog_host.music_player_state import (
    MUSIC_CODE_MAX_CHARS,
    MUSIC_CODE_MAX_LINES,
    MUSIC_CODE_TOPIC,
    MUSIC_CODE_VERSION,
    build_music_code_payload,
    parse_music_code,
)


def test_payload_round_trip():
    lines = ["Clock.bpm = 132", "p1 >> tb303(acid16)", "p2 >> strings(pumped16)"]
    raw = build_music_code_payload("set1:01:A:abc", lines, (1, 2), set_id="set1", section="drop~2", ts=10.0)
    payload = parse_music_code(raw)
    assert MUSIC_CODE_TOPIC == "/voice/music/code"
    assert payload == {"v": MUSIC_CODE_VERSION, "set": "set1", "track": "set1:01:A:abc", "section": "drop~2",
                       "t": 10.0, "lines": lines, "changed": [1, 2]}


def test_payload_is_bounded_and_changed_marks_stay_inside():
    lines = ["x" * 500] * 100
    payload = json.loads(build_music_code_payload("t", lines, (0, 59, 60, 99, -1), ts=1.0))
    assert len(payload["lines"]) == MUSIC_CODE_MAX_LINES
    assert all(len(line) == MUSIC_CODE_MAX_CHARS for line in payload["lines"])
    assert payload["changed"] == [0, 59]


def test_parse_refuses_garbage_and_other_versions():
    good = json.loads(build_music_code_payload("t", ["a"], (0,), ts=1.0))
    assert parse_music_code(json.dumps(good)) is not None
    for bad in ("", "не json", "[]", json.dumps({**good, "v": 2}), json.dumps({**good, "track": ""}),
                json.dumps({**good, "lines": "a"}), json.dumps({**good, "lines": [1]}),
                json.dumps({**good, "changed": [5]}), json.dumps({**good, "changed": ["0"]})):
        assert parse_music_code(bad) is None, bad
