"""Крик зверя и другая просьба в одной реплике (``second_ask.cry_and_rest``, ``turn.cry_beside``; rob_box_project#5542).

Живая модель на колонке, 27.12.2026: «изобрази слона и расскажи анекдот» - два хода из двух крик был, анекдота не было.
Слова рядом с криком не звучат, и форма хода их отбрасывала. Теперь крик зовёт код, остальное - обычный ход.
"""

import asyncio
from dataclasses import replace

import pytest
from test_issue_5542_words_beside_song import SAID, _Ports, _run, _until  # порты с лентой событий

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.second_ask import CryAndRest, cry_and_rest
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.speaker_adapter import recognition_reply
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, command_form
from rob_box_dialog.turn_log import action_ended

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
    assert (done.stage, done.status, done.llm_calls) == ("done", "finished", 1)


@pytest.mark.parametrize("text, part", [
    (f"{CRY} и расскажи о нём", "расскажи о нём"),
    (f"поздравь Машу и {CRY}", "поздравь Машу"),
])
def test_the_model_does_its_part_and_knows_the_whole(text, part):
    """«О нём» - о ком, видно из всей реплики; крик модель не повторяет."""
    ports = _Ports(_says())
    _run(ports, text)
    assert ports.asked[0].endswith(part + kn.CRY_NOTE.format(text=text))


@pytest.mark.parametrize("part, words", [("поздравь Машу", True), ("включи клубняк", False)])
def test_only_words_beside_the_cry_need_speech(part, words):
    """«Поздравь Машу» одной мигалкой не закрыть; к музыке слов не требуется."""
    turn = _Turn("t1", 0, part, VOICE, deadline=None, part_note=kn.CRY_NOTE.format(text=f"{CRY} и {part}"))
    snap = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS)
    assert command_form(turn, snap).needs_speech is words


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


# --- слова не поверх крика ------------------------------------------------------------------------------------------


class _Sounding(_Ports):
    """Крик зазвучал и звучит: исход ``pending``, о конце говорит событие владельца звука (:meth:`cry_ends`)."""

    async def execute(self, actions, snapshot, turn_id):
        results = await super().execute(actions, snapshot, turn_id)
        said = {kn.CHIMERA_TOOL: {"status": "pending", "reason": "started", "data": {"request_id": "r1"}},
                "get_current_time": {"data": {"formatted_time": "семнадцать пять"}}}
        return [replace(result, **said.get(result.tool, {})) for result in results]

    def cry_ends(self):
        self.tape.append("cry ended")
        assert action_ended(self.engine.log, "r1", "done")


def _while_it_cries(ports, text, meanwhile):
    """Ход, посреди крика которого случается ``meanwhile(engine)``."""
    ports.engine = TurnEngine(Session("personality", owners=OWNERS), ports, system_prompt="Ты робот.",
                              sing=lambda *_: "")

    async def scenario():
        turn = asyncio.ensure_future(ports.engine.run(Addressed(text, VOICE)))
        await _until(turn, lambda: kn.CHIMERA_TOOL in ports.tape)
        await asyncio.sleep(0.3)
        await meanwhile(ports.engine)
        return await asyncio.wait_for(turn, kn.CLIP_WAIT_S - 1)  # раньше срока потерянного события

    return asyncio.run(scenario())


@pytest.mark.parametrize("rest, order, said", [
    ("расскажи анекдот", ["ask", "cry ended", "say"], [JOKE]),
    ("скажи который час", ["get_current_time", "cry ended", "say"], ["Сейчас семнадцать пять."]),
    ("скажи ты меня узнал", ["cry ended", "say"], [recognition_reply(None, None, now=0.0)[1]]),
    ("спой хором калинку", ["cry ended", "request_music"], [SAID]),
])
def test_what_follows_waits_for_the_end_of_the_cry(rest, order, said, monkeypatch):
    """Клип играет мимо очереди речи: слова легли бы поверх него. Модель думает, пока крик звучит."""
    monkeypatch.setattr(kn, "RECOGNIZED_VOICE_WAIT_S", 0.01)
    ports = _Sounding(_says())

    async def ends(_engine):
        ports.cry_ends()

    _while_it_cries(ports, f"{CRY} и {rest}", ends)
    assert ports.order(*order) == order and ports.said == said


def test_a_lost_end_of_the_cry_does_not_hold_the_joke(monkeypatch):
    monkeypatch.setattr(kn, "CLIP_WAIT_S", 0.1)
    ports = _Sounding(_says())
    _run(ports, f"{CRY} и расскажи анекдот")
    assert ports.said == [JOKE] and "cry ended" not in ports.tape


def test_a_stop_during_the_cry_cancels_the_joke():
    ports = _Sounding(_says())

    async def enough(engine):
        await engine.run(Addressed("хватит", VOICE))

    done = _while_it_cries(ports, f"{CRY} и расскажи анекдот", enough)
    assert JOKE not in ports.said and (done.status, done.reason) == ("cancelled", "stale_epoch")
