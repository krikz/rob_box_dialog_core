"""В промпте продукта — только то, что он умеет (ADR-0148, ADR-0167; krikz/rob_box_station).

Колонка на свежем ядре получала с каждым вопросом правила про маршруты, экскурсии, задания оператора, камеру и
знакомство по голосу: 12,6 тысячи знаков правил и 4,7 тысячи описания команды, из них о том, чего у неё нет, — две
трети. Тулов этих модель колонки не видит, а говорить о них промпт продолжал. Правило называет владельца тулов, о
которых оно (``PromptRule.owners``), описание команды молчит о поездках, если агенту ехать нечем (``Form.trips``).

У робота все владельцы на месте: его промпт — буква в букву прежний.
"""

import re

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE
from rob_box_dialog.command import Form, form_schema
from rob_box_dialog.owners import OWNERS, TOOL_OWNERS, owned_tools, owner_of
from rob_box_dialog.session import SessionSnapshot
from rob_box_dialog.turn import command_form

#: Владельцы тулов колонки (``station_setup.PROFILE_OWNERS``).
STATION = ("speech", "memory", "clock", "web", "battery")
PERSONALITY = kn.AGENTS[0]
NAMED = re.compile(r"`([a-z_0-9]+)[`(]")


def _named_tools(text):
    """Тулы каталога, которые правило называет в обратных кавычках."""
    return {name for name in NAMED.findall(text) if owner_of(name)}


@pytest.mark.parametrize("agent", [PERSONALITY, kn.TEXT_CHANNEL_AGENT])
def test_the_robot_owns_everything_and_reads_every_rule(agent):
    assert kn.prompt_rules(agent, OWNERS) == kn.prompt_rules(agent)


def test_rules_of_the_speaker_name_only_its_own_tools():
    rules = kn.prompt_rules(PERSONALITY, STATION)
    own = {tool for owner in STATION for tool in TOOL_OWNERS[owner]}
    assert _named_tools(rules) and _named_tools(rules) <= own
    assert not re.search("driv|route|guests|camera|operator|`trip`", rules)
    assert len(rules) < len(kn.prompt_rules(PERSONALITY)) / 4


def test_a_product_with_one_of_the_owners_gets_the_rule():
    """О людях говорят и продукту, который узнаёт их только по голосу, и тому, что видит камерой."""
    about_people = next(rule.text for rule in kn.PROMPT_RULES if rule.key == "people_in_speech")
    assert about_people not in kn.prompt_rules(PERSONALITY, STATION)
    for owner in ("speaker_id", "people", "perception"):
        assert about_people in kn.prompt_rules(PERSONALITY, (*STATION, owner))


def test_a_rule_that_names_a_tool_names_its_owner():
    """Новое правило с именем тула без владельца снова уйдёт продукту, у которого такого тула нет."""
    for rule in kn.PROMPT_RULES:
        assert set(rule.owners) <= set(OWNERS), rule.key
        if PERSONALITY in rule.agents and _named_tools(rule.text):
            assert {owner_of(tool) for tool in _named_tools(rule.text)} & set(rule.owners), rule.key


def _form(owners):
    from rob_box_dialog.turn import _Turn

    snap = SessionSnapshot(agent=PERSONALITY, session_id="t", epoch=0, started_at=0.0, owners=owners)
    return command_form(_Turn("t1", 0, "Расскажи анекдот", VOICE, deadline=None), snap)


def test_the_command_of_a_product_that_does_not_drive_has_no_trips():
    form = _form(STATION)
    assert not form.trips and "goal" in form.closed()
    schema = form_schema(kn.command_schema("json"), form)
    assert kn.STOP_BRIEF_FIELD not in schema["properties"]["actions"]["items"]["properties"]
    fragment = kn.prompt_fragment(schema)
    assert not re.search("поездк|маршрут|приехал|деканат|speak_text", fragment)
    assert "- actions: вызовы тулов" in fragment and "- perform: выступление" in fragment


def test_silent_actions_are_named_only_when_they_exist():
    """«Исключения: тихие действия …» — тоже перечень тулов: чужих в нём нет, а без своих нет и его."""
    assert "тихие действия memory_save — speech с ними звучит;" in kn.prompt_fragment(own=owned_tools(STATION))
    assert "тихие действия" not in kn.prompt_fragment(own=owned_tools(("clock",)))
    assert kn.prompt_fragment(own=owned_tools(OWNERS)) == kn.prompt_fragment()


def test_the_command_of_the_robot_is_described_as_before():
    form = _form(OWNERS)
    assert form.trips and form.goal and Form().trips
    schema = form_schema(kn.command_schema("json"), form)
    assert schema["properties"]["actions"] == kn.command_schema("json")["properties"]["actions"]
    assert "маршрут (до" in kn.prompt_fragment(schema) and "Еду в деканат." in kn.prompt_fragment(schema)
