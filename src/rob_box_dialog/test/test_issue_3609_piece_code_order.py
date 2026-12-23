"""«Сыграй <название>» заказывает код, когда хост нашёл пьесу по имени (rob_box_project#3609).

Живой ход 23.12.2026 20:18:11Z, «сыграй калинку»: 3359 мс, один вызов модели, около 1,9 с из них. Модель переписала
название из реплики в аргумент ``request_music`` - выбирать ей было нечего. Хост узнаёт пьесу в библиотеках робота и
отдаёт путь ``play:named``; дальше заказ собирает ход, как у хора (``code_order``, #5542).
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.code_order import code_order
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, command_form

ROUTE = f"{kn.PLAY_ROUTE}:named"
HEARD = "робот сыграй калинку"
SAID = "Ставлю «Калинка»."


def _snap(agent: str = "personality", owners=OWNERS) -> SessionSnapshot:
    return SessionSnapshot(agent=agent, session_id="t", epoch=0, started_at=0.0, owners=owners)


def _form(text: str, sing: str = ROUTE):
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


# --- семья пути ---


@pytest.mark.parametrize("text", [HEARD, "включи вагнера на ситаре", "сыграй к Элизе", "давай токкату баха на органе"])
def test_a_piece_the_host_knows_is_its_own_family(text):
    assert kn.sing_family(ROUTE, False, text) == "piece"
    assert kn.sing_family(ROUTE, True, text) == "piece"  # музыка играет - тот же заказ, а не живое пение поверх неё
    assert kn.sing_family("", False, text) == ""  # хост пьесы не узнал - решает модель, как раньше


@pytest.mark.parametrize("text, family", [
    ("сыграй битбокс", "beatbox"),
    ("сыграй калинку хором", "choir"),
    ("сыграй что-нибудь химерой", "chimera"),
])
def test_the_words_of_the_phrase_go_before_the_library(text, family):
    """Мутация: вернуть «piece» первым - «сыграй битбокс» нашёл бы в библиотеке однофамильца вместо клипа."""
    assert kn.sing_family("", False, text) == family
    assert kn.sing_family(ROUTE, False, text) == family


def test_the_form_closes_nothing_and_needs_the_order():
    form = kn.SING_FORMS["piece"]
    assert (form.closed_tools, form.needs_perform, form.perform_closed) == ((), False, False)
    assert form.needs_tool == "request_music"
    assert kn.sing_kinds(ROUTE, HEARD) == kn.PERFORM_KINDS


# --- заказ кодом ---


@pytest.mark.parametrize("text", [
    HEARD,
    "Робот, сыграй, пожалуйста, к Элизе на синтезаторе",
    "включи вагнера",
    "играй в пещере горного короля",
])
def test_the_order_is_built_from_the_words_of_the_person(text):
    order = code_order(_form(text), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [
        ("request_music", {"intent": "melody", "text": text})]
    assert order.speech is None and order.perform is None


def test_no_route_no_order():
    """Хост пьесу не узнал: «сыграй что-нибудь весёлое» - выбор за моделью."""
    assert code_order(_form(HEARD, sing=""), _snap()) is None


def test_a_second_request_in_the_phrase_goes_to_the_model():
    assert code_order(_form("сыграй калинку погромче"), _snap()) is None


def test_the_order_needs_the_tool_of_the_agent():
    assert code_order(_form(HEARD), _snap(agent="telegram")) is not None
    silent = tuple(owner for owner in OWNERS if owner != "music")
    assert code_order(_form(HEARD), _snap(owners=silent)) is None


def test_the_question_of_the_code_is_not_in_the_schema_of_the_model():
    """``known`` спрашивает код хоста: увидит его модель - закажет вопрос вместо музыки."""
    intents = get_tool("request_music").parameters["properties"]["intent"]["enum"]
    assert "melody" in intents
    assert not {kn.KNOWN_INTENT, kn.BACKING_INTENT} & set(intents)
    assert kn.KNOWN_INTENT != kn.BACKING_INTENT


# --- ход целиком ---


class _Ports:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([tool.name for tool in tools])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [(call.tool, dict(call.args)) for call in actions]
        return [
            ActionResult(f"{turn_id}/{at}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                         "done", None, {"source_message": SAID})
            for at, call in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return "sp"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return {"status": "pending"}


def _turn(ports, text, route, **addressed):
    engine = TurnEngine(Session("personality", owners=OWNERS), ports, system_prompt="Ты робот.",
                        sing=lambda text, recent, playing: route)
    return asyncio.run(engine.run(Addressed(text, VOICE, **addressed)))


def test_the_live_phrase_is_ordered_without_the_model():
    ports = _Ports()
    done = _turn(ports, HEARD, ROUTE)
    assert ports.asked == []
    assert ports.executed == [("request_music", {"intent": "melody", "text": HEARD})]
    assert ports.said == [SAID]
    assert (done.stage, done.status, done.llm_calls, done.reason) == ("done", "finished", 0, "code_order")


def test_an_unknown_piece_reaches_the_model_as_before():
    ports = _Ports([Answer(Command(actions=(ToolCall("request_music", {"intent": "melody", "text": HEARD}),)))])
    done = _turn(ports, HEARD, "")
    assert len(ports.asked) == 1 and done.llm_calls == 1
    assert ports.executed == [("request_music", {"intent": "melody", "text": HEARD})]
