"""Тестовый профиль робота в тестах ядра совпадает с настоящим профилем робота (ADR-0167 Ш1б-2б, Ш1б-3).

Вейки и персона робота живут в профиле робота (``docker/sound/config/assistant.yaml`` → ``wake_words.yaml``,
``persona.txt``); у ядра их нет.
Тесты ядра (``src/rob_box_dialog/test``) - правила над речью робота - держат копию профиля в
``fixtures/robot_profile``, чтобы жить и без репо робота. Копия обязана совпадать с оригиналом: расхождение - тесты
ядра проверяют не тот список, что слышит робот (класс ошибки #1252).

Профиль робота кладёт наложение чекаута робота (``scripts/ci/robot_overlay.sh``, в CI ядра и в «G: Core Cross-Check»
робота); без него сверка пропускается. До rob_box_project#4932 шаг 7 файл жил в ``tests/unit/dialog`` - стенд и его
тесты теперь только у робота.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from rob_box_dialog.owners import TOOL_OWNERS
from rob_box_dialog.profile import load_profile

REPO = Path(__file__).resolve().parents[3]
ROBOT = REPO / "docker" / "sound" / "config"
FIXTURE = REPO / "src" / "rob_box_dialog" / "test" / "fixtures" / "robot_profile"

pytestmark = pytest.mark.skipif(not (ROBOT / "assistant.yaml").is_file(), reason="нет docker/ (без профиля робота)")


def test_fixture_wake_table_is_the_robot_wake_table():
    robot = yaml.safe_load((ROBOT / "wake_words.yaml").read_text(encoding="utf-8"))
    fixture = yaml.safe_load((FIXTURE / "wake_words.yaml").read_text(encoding="utf-8"))
    assert fixture == robot


def awaited(owners, tools):
    """Владельцы, чьих тулов у робота ещё нет: в ядре они появляются раньше, и робот впишет их в профиль вместе с тулом, с
    новым пином. Вписать заранее нельзя - прежнее ядро такого владельца не знает и профиль не загрузит."""
    return {owner for owner in owners if not set(TOOL_OWNERS[owner]) & tools}


def test_fixture_profile_is_the_robot_profile():
    robot, fixture = load_profile(ROBOT), load_profile(FIXTURE)
    catalog = json.loads((ROBOT / "tool_catalog.json").read_text(encoding="utf-8"))
    early = awaited(set(fixture.owners) - set(robot.owners), {tool["name"] for tool in catalog["tools"]})
    assert (
        fixture.name,
        fixture.wake_personality,
        fixture.wake_operator,
        fixture.persona,
        fixture.operator_persona,
        tuple(owner for owner in fixture.owners if owner not in early),
    ) == (
        robot.name,
        robot.wake_personality,
        robot.wake_operator,
        robot.persona,
        robot.operator_persona,
        robot.owners,
    )


def test_an_owner_waits_only_until_the_robot_gets_its_tool():
    assert awaited({"later", "clock"}, {"get_current_time"}) == {"later"}
    assert awaited({"later"}, {"later"}) == set(), "тул есть, а в профиле его владельца нет - модель тула не увидит"
