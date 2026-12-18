"""Объединение allowlist шва ядра и робота перед гардом CI ядра (``seam_allowlist_merge.py``)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import seam_allowlist_merge as merge  # noqa: E402

CORE = {
    "version": 1,
    "publishers_without_local_subscriber": {"/a": "ядро", "/shared": "описание ядра"},
    "subscribers_without_local_publisher": {},
    "action_tools_without_event_source": {"tool_x": "ядро"},
}
ROBOT = {
    "version": 7,
    "publishers_without_local_subscriber": {"/shared": "описание робота", "/hil/state": "робот"},
    "subscribers_without_local_publisher": {"/perception/people/names": "робот"},
}


def test_robot_entries_join_the_core_ones_and_the_core_keeps_its_own():
    result = merge.merged(CORE, ROBOT)
    assert result["version"] == 1, "прочие поля - ядра"
    assert result["publishers_without_local_subscriber"] == {
        "/shared": "описание ядра", "/hil/state": "робот", "/a": "ядро"}
    assert result["subscribers_without_local_publisher"] == {"/perception/people/names": "робот"}
    assert result["action_tools_without_event_source"] == {"tool_x": "ядро"}
    assert merge.added(CORE, result) == {
        "publishers_without_local_subscriber": ["/hil/state"],
        "subscribers_without_local_publisher": ["/perception/people/names"],
    }


def test_main_rewrites_the_working_copy_of_the_core_allowlist(tmp_path, capsys):
    core_path, robot_path = tmp_path / "core.json", tmp_path / "robot.json"
    core_path.write_text(json.dumps(CORE, ensure_ascii=False), encoding="utf-8")
    robot_path.write_text(json.dumps(ROBOT, ensure_ascii=False), encoding="utf-8")
    assert merge.main(["merge", str(robot_path), str(core_path)]) == 0
    written = json.loads(core_path.read_text(encoding="utf-8"))
    assert "/hil/state" in written["publishers_without_local_subscriber"]
    assert "/hil/state" in capsys.readouterr().out


def test_without_the_robot_allowlist_it_says_how_to_call_it(capsys):
    assert merge.main(["merge"]) == 2
    assert "seam_allowlist_merge.py" in capsys.readouterr().err
