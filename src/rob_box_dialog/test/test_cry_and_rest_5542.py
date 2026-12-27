"""Крик зверя и другая просьба в одной реплике (``second_ask.cry_and_rest``, ``turn.cry_beside``; rob_box_project#5542).

Живая модель на колонке, 27.12.2026: «изобрази слона и расскажи анекдот» - два хода из двух крик был, анекдота не было.
Слова рядом с криком не звучат, и форма хода их отбрасывала. Теперь крик зовёт код, остальное - обычный ход.
"""

import asyncio

import pytest
from test_issue_5542_words_beside_song import _Ports, _run  # порты с лентой событий

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.second_ask import CryAndRest, cry_and_rest
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine

JOKE = "Заходит слон в бар."
CRY = "изобрази слона"
CRY_ORDER = (kn.CHIMERA_TOOL, {"creature": "слон", "text": CRY})


def _says(text=JOKE, **command):
    return Answer(Command(speech=text, **command), "deepseek")


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch):
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)


# --- разбор реплики -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, cry, rest, cry_first", [
    ("изобрази слона и расскажи анекдот", CRY, "расскажи анекдот", True),
    ("изобрази слона расскажи анекдот", CRY, "расскажи анекдот", True),  # распознаватель «и» теряет
    ("Изобрази слона. Расскажи сказку", "Изобрази слона.", "Расскажи сказку", True),
    ("изобрази слона, а потом расскажи анекдот про Вовочку и учительницу", CRY,
     "расскажи анекдот про Вовочку и учительницу", True),
    ("порычи аллигатором и поздравь Машу с днём рождения", "порычи аллигатором", "поздравь Машу с днём рождения", True),
    ("полай как тюлень и включи клубняк", "полай как тюлень", "включи клубняк", True),
    ("изобрази слона и скажи который час", CRY, "скажи который час", True),
    ("поздравь Машу и порычи аллигатором", "порычи аллигатором", "поздравь Машу", False),
    ("расскажи анекдот, а потом изобрази слона", CRY, "расскажи анекдот", False),
])
def test_the_cry_and_the_rest_are_told_apart(text, cry, rest, cry_first):
    assert cry_and_rest(text) == CryAndRest(cry, rest, cry_first)


@pytest.mark.parametrize("text", [
    "изобрази слона",
    "изобрази слона погромче",
    "изобрази слона и погромче",
    "изобрази слона и тюленя",  # двух зверей код не зовёт
    "изобрази слона и тюленя и расскажи анекдот",
    "изобрази слона и скажи",  # что сказать - не названо
    "изобрази слона и поезжай на кухню",  # поездку с остальным связывает вереница модели
    "если Маша дома, изобрази слона и расскажи анекдот",
    "расскажи сказку и изобрази слона",  # конца сказки крик ждал бы зря
    "включи клубняк и изобрази слона",
    "расскажи про слона и крокодила",
    "расскажи, как кричит слон, и почему",
    "спой калинку и поздравь всех",
])
def test_one_request_or_an_unclear_border(text):
    assert cry_and_rest(text) is None


# --- ход ------------------------------------------------------------------------------------------------------------


def test_the_cry_sounds_first_and_the_joke_follows():
    ports = _Ports(_says())
    done = _run(ports, f"{CRY} и расскажи анекдот")
    assert ports.order(kn.CHIMERA_TOOL, "ask") == [kn.CHIMERA_TOOL, "ask"]
    assert ports.executed == [CRY_ORDER] and JOKE in ports.said
    assert ports.asked[0].endswith("расскажи анекдот"), "модель видит только свою часть"
    assert (done.stage, done.status, done.llm_calls) == ("done", "finished", 1)


def test_words_asked_before_the_cry_are_said_before_it():
    ports = _Ports(_says("С праздником, Маша!"), speaks=lambda *speech: ports.sounds(*speech, 0.1))
    _run(ports, f"поздравь Машу и {CRY}")
    assert ports.order("ask", "heard", kn.CHIMERA_TOOL)[:3] == ["ask", "heard", kn.CHIMERA_TOOL]
    assert ports.said[0] == "С праздником, Маша!" and ports.executed == [CRY_ORDER]


def test_the_rest_may_be_an_order_of_the_code_too():
    ports = _Ports()
    _run(ports, f"{CRY} и спой хором калинку")
    assert ports.executed == [CRY_ORDER, ("request_music", {"intent": "melody", "text": "спой хором калинку"})]
    assert ports.asked == []


def test_the_model_orders_music_beside_the_cry():
    club = ToolCall("request_music", {"intent": "club", "text": "клубняк"})
    ports = _Ports(Answer(Command(actions=(club,)), "deepseek"))
    _run(ports, f"{CRY} и включи клубняк")
    assert [tool for tool, _ in ports.executed] == [kn.CHIMERA_TOOL, "request_music"]


def test_without_the_cry_tool_the_phrase_stays_whole():
    """Криков у продукта нет - делить нечего: вся реплика идёт модели."""
    silent = tuple(owner for owner in OWNERS if owner != "sound")
    assert len(silent) < len(OWNERS)
    ports = _Ports(_says())
    ports.engine = TurnEngine(Session("personality", owners=silent), ports, system_prompt="Ты робот.")
    asyncio.run(ports.engine.run(Addressed(f"{CRY} и расскажи анекдот", VOICE)))
    assert ports.said == [JOKE] and ports.asked[0].endswith(f"{CRY} и расскажи анекдот")
