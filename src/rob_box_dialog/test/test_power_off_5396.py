"""«Робот, выключайся» (rob_box_project#5396): тул ``power_off`` в ядре - слова, вопрос, «да», фразы.

Робот гасил только его выключатель, а внезапное отключение портит карты памяти плат. Теперь он гаснет сам: тул просит
агента здоровья робота погасить платы. Включить его потом можно только кнопкой, поэтому тул сначала спрашивает
(``needs_power_confirmation``), а «да» исполняет код.

LLM нет: ответы модели - заготовки. В каталоге пакета тул скрыт, видимым его делает каталог робота (``power_visible``).
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import tool_ask, tools_view
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult, phrase_from_result
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for, words  # noqa: E402

TOOL = "power_off"
REASON = "needs_power_confirmation"
RULE = kn.TOOL_QUESTIONS[(TOOL, REASON)]
QUESTION = "Выключиться совсем? Включит меня потом только кнопка питания."
BYE = "Выключаюсь. Через минуту нажмите кнопку питания."


@pytest.fixture(autouse=True)
def power_visible(monkeypatch):
    """Тул в срезе голоса, как у робота."""
    tools_for = tools_view.tools_for
    monkeypatch.setattr(tools_view, "tools_for", lambda spec, owners=None: (*tools_for(spec, owners), TOOL))


class Robot(Ports):
    """Стенд с тулом робота: без ``confirm`` спрашивает, с ``confirm`` прощается."""

    async def execute(self, actions, snapshot, turn_id):
        out = []
        for n, call in enumerate(actions):
            assert call.tool == TOOL
            confirmed = call.args.get("confirm") is True
            self.log.append(("power_off", confirmed))
            out.append(ActionResult(
                f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, TOOL, kn.TOOL_CLASSES[TOOL],
                "done" if confirmed else "rejected", None if confirmed else REASON,
                {"summary": BYE} if confirmed else {"question": QUESTION}))
        return out


def switch_off(**args):
    return Answer(Command(actions=(ToolCall(TOOL, args),)), "stub")


def run(ports, *texts):
    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        for text in texts:
            await engine.run(Addressed(text, VOICE))
            await settle(engine)

    asyncio.run(main())
    return [row for row in ports.log if row[0] in ("power_off", "say")]


def _names(text, carry=()):
    snapshot = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)
    return [tool.name for tool in available_tools(snapshot, text=text, carry=carry)]


# -- ядро знает тул ---------------------------------------------------------------------------------------------------


def test_the_tool_has_its_owner_and_the_package_keeps_it_hidden():
    """У колонки и консоли гасить нечего: владельца питания в их профиле нет, а в каталоге пакета тул скрыт."""
    assert owner_of(TOOL) == "battery" and kn.TOOL_CLASSES[TOOL] == "action.local"
    tool = get_tool(TOOL)
    assert not (tool.llm_visible or tool.operator_visible or tool.telegram_visible)
    assert tool.destructive is True and set(tool.parameters["properties"]) == {"confirm"}


@pytest.mark.parametrize("text", [
    "Робот, выключайся", "Робот, выключись, пожалуйста", "Робот, отключайся, мы уходим", "Робот, отключись",
    "Робот, вырубайся", "Робот, выключи себя", "Робот, пора выключаться", "Робот, заверши работу",
    "Роббокс, можешь отключиться", "Робот, выключи питание",
])
def test_words_about_the_robot_itself_open_the_tool(text):
    assert TOOL in _names(text)


@pytest.mark.parametrize("text", [
    "Робот, выключи музыку", "Робот, выключи свет", "Робот, выключи звук", "Робот, заверши экскурсию",
    "Робот, хватит", "Робот, спокойной ночи", "Робот, расскажи про работу", "Робот, как ты себя чувствуешь?",
])
def test_words_about_other_things_do_not(text):
    assert TOOL not in _names(text)


def test_the_tool_does_not_stay_for_the_next_turn():
    """«Хорошо, остаюсь» - и разговор идёт дальше: в следующем ходе тула нет, пока о нём не попросят."""
    assert TOOL not in _names("расскажи анекдот", carry=("power",))


# -- вопрос и ответ --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["да", "Да, выключайся", "да, совсем", "ага, выключайся", "выключайся", "подтверждаю"])
def test_these_words_agree(text):
    assert tool_ask.answer(text, RULE) is True


@pytest.mark.parametrize("text", ["нет", "не выключайся", "не надо", "нет, останься", "отмена", "передумал"])
def test_these_words_refuse(text):
    assert tool_ask.answer(text, RULE) in (False, None), "согласием это не бывает"


@pytest.mark.parametrize("text", ["ладно", "ок", "хорошо", "а что будет?", "да ладно", "выключи музыку"])
def test_vague_words_do_not_switch_the_robot_off(text):
    assert tool_ask.answer(text, RULE) is not True


def test_the_robot_asks_and_goes_off_only_after_yes():
    """«Да» исполняет код: ответа модели на этом ходе нет, фразы - из данных тула."""
    ports = Robot([switch_off()])
    assert run(ports, "Робот, выключайся", "Робот, да") == [
        ("power_off", False), ("say", QUESTION), ("power_off", True), ("say", BYE)]


def test_the_models_own_confirm_is_not_an_answer():
    """Модель прислала ``confirm`` сама: код его снимает, робот всё равно спрашивает."""
    ports = Robot([switch_off(confirm=True)])
    assert run(ports, "Робот, выключайся") == [("power_off", False), ("say", QUESTION)]


def test_no_keeps_the_robot_on_and_the_talk_goes_on():
    ports = Robot([switch_off(), words("Колобок повесился.")])
    said = run(ports, "Робот, выключайся", "Робот, нет", "Робот, расскажи анекдот")
    assert said[:2] == [("power_off", False), ("say", QUESTION)]
    assert said[2][1] in ("Хорошо, остаюсь.", "Понял, остаюсь с вами.")
    assert said[3:] == [("say", "Колобок повесился.")]


def test_a_failure_is_said_in_the_words_of_the_tool():
    failed = ActionResult("t1/0", 0, "personality", TOOL, "action.local", "rejected", "power_off_failed",
                          {"summary": "Не выключаюсь: идёт проверка на стенде."})
    assert phrase_from_result(failed).text == "Не выключаюсь: идёт проверка на стенде."
