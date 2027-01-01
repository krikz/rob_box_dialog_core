"""«Что ты слышишь?» - тул ``hear_around`` в ядре (rob_box_project#7608): класс, срок, слова среза и обещание.

Робот молча слушает несколько секунд после собственных слов, поэтому до вызова - «Сейчас прислушаюсь.», а срок свой. В каталоге
пакета тул скрыт, как ``read_text``: видимым его делает каталог робота.
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import parse
from rob_box_dialog.execute import wait_s
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for, words  # noqa: E402

HEAR = kn.HEAR_TOOL
PROMISE = "Сейчас прислушаюсь."  # литерал: ловит дрейф ru.yaml
ASKED = "Робот, что ты слышишь?"
TOLD = "Слышу воду, слева, негромко."


@pytest.fixture(autouse=True)
def hear_visible(monkeypatch):
    """Тул в срезе голоса, как у робота."""
    tools_for = tools_view.tools_for
    monkeypatch.setattr(tools_view, "tools_for", lambda spec, owners=None: (*tools_for(spec, owners), HEAR))


class Listening(Ports):
    """Стенд, где ухо слышит воду."""

    async def execute(self, actions, snapshot, turn_id):
        (call,) = actions
        self.log.append(("hear", call.tool))
        data = {"sounds": ["вода"], "side": "слева", "loudness": "негромко"}
        return [ActionResult(f"{turn_id}/0", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool], "done", None, data)]


def _names(text):
    snapshot = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)
    return [tool.name for tool in available_tools(snapshot, text=text)]


def test_listening_is_a_long_query_of_the_perception_owner():
    assert kn.TOOL_CLASSES[HEAR] == "query" and owner_of(HEAR) == "perception"
    assert wait_s(HEAR, "query") == kn.HEAR_WAIT_S
    tool = get_tool(HEAR)
    assert tool.parameters["properties"] == {} and tool.read_only and not tool.llm_visible


@pytest.mark.parametrize("text", [
    ASKED, "Робот, прислушайся", "что слышно?", "откуда этот звук?", "что там шумит?", "что это за писк", "откуда капает?",
    "кто там стучит?", "с какой стороны шум?", "тихо ли тут?", "Робот, где это пищит?", "тут шумно?", "сколько децибел?",
    "насколько громко тут?", "ты слышишь этот писк?", "слышишь, капает?", "какие звуки ты слышишь?", "слышно кого-нибудь?",
    "узнай, откуда гул", "проверь, где капает",
])
def test_words_about_sounds_open_the_ear(text):
    assert HEAR in _names(text)


@pytest.mark.parametrize("text", [
    "ты меня слышишь?", "сделай потише", "не шуми", "включи шум дождя", "что ты видишь?", "откуда ты родом?", "что за музыка играет?",
    "какие звуки ты умеешь?", "говори громче", "слышишь, поехали", "проверь заряд",
])
def test_other_talk_does_not(text):
    assert HEAR not in _names(text)


def test_the_robot_promises_listens_and_tells():
    ports = Listening([Answer(parse({"actions": [{"tool": HEAR, "args": {}}]}), "stub"), words(TOLD)])

    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        await engine.run(Addressed(ASKED, VOICE))
        await settle(engine)

    asyncio.run(main())
    said = [what for kind, what in ports.log if kind in ("say", "hear")]
    assert said == [PROMISE, HEAR, TOLD]
