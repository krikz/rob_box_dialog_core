"""Владельцы тулов продукта доходят до его системного промпта (``assemble_llm``; krikz/rob_box_station)."""

import types

from rob_box_dialog import knowledge as kn
from rob_box_dialog.owners import OWNERS
from rob_box_dialog_host.command_bridge import wrapper_for
from rob_box_dialog_host.dialog_v2_ports import CallCounter, assemble_llm, system_prompt
from rob_box_harness.core import assembly
from rob_box_llm.provider import ProviderCapabilities

STATION = ("speech", "memory", "clock", "web", "battery")


def test_the_chain_is_built_with_the_rules_of_the_product(monkeypatch):
    monkeypatch.setattr(assembly, "build_llm_chain", lambda spec: spec)
    _chain, speaker = assemble_llm(["deepseek"], CallCounter(), prompt="Ты колонка.", owners=STATION)
    _chain, robot = assemble_llm(["deepseek"], CallCounter(), prompt="Ты робот.", owners=OWNERS)
    assert speaker == "Ты колонка.\n\n" + kn.prompt_rules("personality", STATION)
    assert robot == "Ты робот.\n\n" + kn.prompt_rules("personality")
    assert "stop_navigation" in robot and "stop_navigation" not in speaker


def test_the_command_is_described_with_the_tools_of_the_product():
    provider = types.SimpleNamespace(name="deepseek", capabilities=ProviderCapabilities(tools=True, tool_choice=True))

    def described(owners):
        messages, _tools, _settings = wrapper_for(owners=owners)(provider).shape([], [], None)
        return messages[0].content

    assert "register_speaker" in described(OWNERS) and described(OWNERS) == described(None)
    assert "memory_save" in described(STATION) and "register_speaker" not in described(STATION)


def test_without_a_profile_every_rule_is_there():
    assert system_prompt("Ты робот.", "personality") == "Ты робот.\n\n" + kn.prompt_rules("personality")
