"""«Что тут написано?» - тул ``read_text`` в ядре (rob_box_project#7302): класс, срок, слова среза, обещание, ответ.

Слово Шифу 26.12.2026 (ТГ 20:21Z) на «робот читает таблички»: «да, это должно быть как-то в контексте ну или в карте
где такое было написано». Кадр читает облачная визуальная модель робота (3-16 с), ядро даёт тулу место в разговоре: до
вызова - «Сейчас прочту.», после - слова модели по данным; прочитанное остаётся в ``recent_actions`` следующих ходов.

LLM нет: ответы модели - заготовки, владелец тула - заглушка стенда остановок (``stop_stand``). В каталоге пакета тул
скрыт, как ``observe``: здесь он видим (``read_visible``).
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import parse, validate
from rob_box_dialog.execute import transport_timeouts, wait_s
from rob_box_dialog.owners import OWNERS, owner_of
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools, stop_slice
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for, words  # noqa: E402

READ = kn.READ_TEXT_TOOL
PROMISE = "Сейчас прочту."  # литерал: ловит дрейф ru.yaml
SIGN = {"text": "Осторожно, ступенька", "place": "табличка на стене"}
TOLD = "Тут написано: «Осторожно, ступенька»."
ASKED = "Робот, что тут написано?"


@pytest.fixture(autouse=True)
def read_visible(monkeypatch):
    """Тул в срезе голоса, как у робота (в каталоге пакета он скрыт)."""
    tools_for = tools_view.tools_for
    monkeypatch.setattr(tools_view, "tools_for", lambda spec, owners=None: (*tools_for(spec, owners), READ))


class Reading(Ports):
    """Стенд, где чтение отвечает своими данными (``seen``) и пишет в журнал ``("read", что прочитать)``."""

    def __init__(self, answers, seen=None, **kwargs):
        super().__init__(answers, **kwargs)
        self.seen = {"texts": [SIGN]} if seen is None else seen

    async def execute(self, actions, snapshot, turn_id):
        out = []
        for n, call in enumerate(actions):
            assert call.tool == READ
            self.log.append(("read", call.args.get("what", "")))
            status = "rejected" if self.seen.get("reason") else "done"
            out.append(ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, call.tool,
                                    kn.TOOL_CLASSES[call.tool], status, self.seen.get("reason"),
                                    {**dict(call.args), **self.seen}))
        return out


def _snap():
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)


def read(what=""):
    return Answer(parse({"actions": [{"tool": READ, "args": {"what": what}}]}), "stub")


def run(ports, *texts, session=None):
    async def main():
        engine = engine_for(ports, session or Session("personality", owners=OWNERS))
        for text in texts:
            await engine.run(Addressed(text, VOICE))
            await settle(engine)

    asyncio.run(main())


def _names(text):
    return [tool.name for tool in available_tools(_snap(), text=text)]


# -- ядро знает тул ---------------------------------------------------------------------------------------------------


def test_reading_is_a_long_query_of_the_perception_owner():
    assert kn.TOOL_CLASSES[READ] == "query", "итог - данные модели хода: по ним она говорит"
    assert owner_of(READ) == "perception"
    assert wait_s(READ, "query") == kn.READ_TEXT_WAIT_S == 40.0
    assert transport_timeouts()[READ] == 40.0 + kn.ACTION_GRACE_S
    tool = get_tool(READ)
    assert set(tool.parameters["properties"]) == {"what"} and tool.parameters["required"] == []
    assert tool.read_only is True and tool.llm_visible is False, "видимым его делает каталог робота"


@pytest.mark.parametrize("text", [
    "что тут написано?", "Робот, прочитай табличку", "прочти надпись на двери", "что там на вывеске",
    "прочитай, что там", "прочитай эту бумажку", "сколько стоит, глянь на ценник", "зачитай это вслух",
    "Робот, какой это кабинет?", "что это за аудитория",
])
def test_words_about_writing_open_the_reading(text):
    assert READ in _names(text)


@pytest.mark.parametrize("text", ["прочитай стих про осень", "почитай рэп", "что ты видишь?", "поезжай в холл"])
def test_a_poem_or_a_look_around_does_not(text):
    assert READ not in _names(text)


def test_the_note_of_a_stop_keeps_the_reading():
    """«Съезди к двери и прочитай, что на табличке»: в ходе остановки тул виден по словам поручения."""
    note = kn.STOP_NOTE.format(place="дверь", brief="Прочитай, что написано на табличке, и запомни.")
    names = [tool.name for tool in stop_slice(available_tools(_snap(), text=note), _snap())]
    assert READ in names


def test_a_command_with_the_reading_is_valid():
    cmd = parse({"actions": [{"tool": READ, "args": {"what": "табличка на двери"}}]})
    assert validate(cmd, [READ]) == cmd


def test_the_tool_itself_says_to_repeat_the_writing_word_for_word():
    """Правила в промпте нет: оно ехало бы в каждом ходе, а описание тула - только там, где тул виден."""
    description = get_tool(READ).description
    assert "слово в слово, без догадок" in description and "Список пуст" in description
    assert not [rule for rule in kn.PROMPT_RULES if rule.key == "read"]


# -- ход: обещание, чтение, ответ по прочитанному -----------------------------------------------------------------


def test_the_robot_promises_reads_and_says_what_is_written():
    ports = Reading([read(), words(TOLD)])
    run(ports, ASKED)
    assert ports.log == [("ask", ASKED), ("say", PROMISE), ("read", ""), ("ask", ports.log[3][1]), ("say", TOLD)]
    messages, _tools = ports.asked[1]
    assert any("Осторожно, ступенька" in str(message) for message in messages), "прочитанное - модели"


def test_what_was_read_stays_in_the_conversation():
    """«А что там было написано?» следующим ходом: прочитанное лежит в снимке, камера не нужна."""
    ports = Reading([read(), words(TOLD), words("Там было написано: «Осторожно, ступенька».")])
    run(ports, ASKED, "Робот, а что там было написано?")
    messages, _tools = ports.asked[2]
    assert any("табличка на стене" in str(message) for message in messages), "место видно только в данных тула"
    assert [row for row in ports.log if row[0] == "read"] == [("read", "")], "второй раз не читал"


def test_a_refusal_goes_to_the_model_with_its_reason():
    said = "Камера молчит, прочитать не могу."
    ports = Reading([read(), words(said)], seen={"reason": "camera_silent"})
    run(ports, ASKED)
    messages, _tools = ports.asked[1]
    assert any("camera_silent" in str(message) for message in messages) and ports.log[-1] == ("say", said)


def test_no_promise_in_silence():
    session = Session("personality", owners=OWNERS)
    session.push_scene("Silence", "user")
    ports = Reading([read(), words(TOLD)])
    run(ports, ASKED, session=session)
    assert ("say", PROMISE) not in ports.log
