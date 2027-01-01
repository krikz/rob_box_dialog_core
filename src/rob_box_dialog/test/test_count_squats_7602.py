"""«Посчитай приседания» - тул ``count_squats`` в ядре (rob_box_project#7602): класс, слова среза, что робот говорит.

Тул отвечает сразу, а считает сам, минуты: ход его не ждёт. Говорит код словами тула. В каталоге пакета он скрыт, как ``hear_around``:
видимым его делает каталог робота.
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import parse
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for  # noqa: E402

SQUATS = kn.SQUATS_TOOL
ASKED = "Робот, посчитай мои приседания"
START = "Считаю до 20. Встань передо мной метрах в двух, чтобы я видел колени."
REFUSED = "Приседания пока не посчитаю: позу людей я сейчас не разбираю."


@pytest.fixture(autouse=True)
def squats_visible(monkeypatch):
    """Тул в срезе голоса, как у робота."""
    tools_for = tools_view.tools_for
    monkeypatch.setattr(tools_view, "tools_for", lambda spec, owners=None: (*tools_for(spec, owners), SQUATS))


class Gym(Ports):
    """Стенд, где тренер готов или нет."""

    def __init__(self, answers, status="done", summary=START):
        super().__init__(answers)
        self.status, self.summary = status, summary

    async def execute(self, actions, snapshot, turn_id):
        (call,) = actions
        self.log.append(("count", call.args.get("goal")))
        reason = None if self.status == "done" else "pose_off"
        data = {"summary": self.summary}
        return [ActionResult(f"{turn_id}/0", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool], self.status, reason, data)]


def _names(text):
    snapshot = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)
    return [tool.name for tool in available_tools(snapshot, text=text)]


def test_counting_is_a_quick_local_action_of_the_perception_owner():
    assert kn.TOOL_CLASSES[SQUATS] == "action.local" and owner_of(SQUATS) == "perception"
    tool = get_tool(SQUATS)
    assert set(tool.parameters["properties"]) == {"goal"} and not tool.llm_visible


@pytest.mark.parametrize("text", [
    ASKED, "давай приседать", "считай, сколько раз я присяду", "потренируй меня", "Робот, сделаем зарядку", "будь моим тренером",
    "проведи тренировку", "давай разомнёмся", "давай зарядку", "помоги мне с зарядкой", "давай позанимаемся спортом", "сколько я присел?",
])
def test_words_about_squats_open_the_trainer(text):
    assert SQUATS in _names(text)


@pytest.mark.parametrize("text", [
    "встань на зарядку", "где моя зарядка?", "сколько осталось зарядки?", "сядь рядом", "посчитай до десяти", "кто тут сидит?",
    "расскажи про спорт", "напомни про зарядку телефона",
])
def test_other_talk_does_not(text):
    assert SQUATS not in _names(text)


@pytest.mark.parametrize("status, summary", [("done", START), ("rejected", REFUSED)])
def test_the_robot_says_the_words_of_the_tool(status, summary):
    ports = Gym([Answer(parse({"actions": [{"tool": SQUATS, "args": {"goal": 20}}]}), "stub")], status, summary)

    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        await engine.run(Addressed(ASKED, VOICE))
        await settle(engine)

    asyncio.run(main())
    assert ("count", 20) in ports.log
    assert [what for kind, what in ports.log if kind == "say"] == [summary]
