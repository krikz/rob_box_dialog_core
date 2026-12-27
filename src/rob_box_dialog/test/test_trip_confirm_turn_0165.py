"""Режим подтверждения поездок в ходе: слова → режим → вопрос или сразу в путь (ADR-0165 §9.3, ``turn.told_confirm``).

Слово владельца 27.12.2026 (Telegram, 06:05Z): «давай добавим режим подтверждения, можно ему сказать чтоб не
переспрашивал и будет ехать без подтверждения, ну и можно попросить чтобы всегда с подтверждением и тогда будет
спрашивать». Не говорили ничего - как было: голосом сразу, маршрут из чата - вопросом.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, trip_ask
from rob_box_dialog.address import (PERFORM_ANSWER, SOURCE_TELEGRAM, STOP_REPLY, VOICE, Addressed, NotAddressed,
                                    decide_in_session)
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.command import Command, Invalid, current_form, parse, validate
from rob_box_dialog.session import Session
from rob_box_dialog.trip_confirm import ALWAYS, NEVER
from rob_box_dialog.turn import Answer, settle
from stop_stand import Ports, engine_for, trip, words  # noqa: E402 — стенд рядом

ONE = "Поехать: холл? Скажи «да» — поеду."
TWO = "Маршрут: холл, потом кухня. Поехали?"


class Mode:
    """Порт хоста: режим и сколько раз его меняли."""

    def __init__(self, mode=""):
        self.mode, self.told = mode, []

    def set(self, mode):
        self.mode = mode
        self.told.append(mode)


def going(*names, speech="Еду."):
    return Answer(parse({"speech": speech, "actions": [trip(name) for name in names]}), "stub")


def talk(answers, *lines, mode="", agent="personality", port=True, ports=Ports):
    """Разговор: ``(реплика, источник)`` по очереди. Возвращает порты: ``confirm`` - режим, ``said`` и ``rides``."""
    ports = ports(answers)
    ports.confirm = Mode(mode)
    if port:
        ports.trip_confirm = ports.confirm
    session = Session(agent)

    async def main():
        engine = engine_for(ports, session)
        for text, source in lines:
            await engine.run(Addressed(text, source))
            await asyncio.sleep(0.01)  # реплика отзвучала - окно ответа открыто
            await settle(engine)

    asyncio.run(main())
    ports.said = [text for kind, text in ports.log if kind == "say"]
    ports.rides = [name for kind, name in ports.log if kind == "go"]
    ports.asks_now = trip_ask.pending(session)
    return ports


# --- режим словами ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, mode", [
    ("Робот, всегда спрашивай перед поездкой", ALWAYS), ("Робот, не переспрашивай", NEVER),
    ("Робот, хватит переспрашивать", NEVER),
])
def test_words_change_the_mode_without_the_model(text, mode):
    ports = talk([], (text, VOICE))
    assert ports.confirm.told == [mode] and ports.asked == []
    assert ports.said[0] in phrases.catalog()[kn.TRIP_CONFIRM_PHRASES[mode]] and len(ports.said) == 1


def test_host_without_the_mode_hears_ordinary_words():
    ports = talk([words("Хорошо.")], ("Робот, не переспрашивай", VOICE), port=False)
    assert len(ports.asked) == 1 and ports.said == ["Хорошо."]


def test_people_at_a_stop_do_not_change_the_mode():
    ports = talk([words("Как скажете.")], ("не переспрашивай", STOP_REPLY))
    assert ports.confirm.told == []


# --- «всегда спрашивай» ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("yes", [("да", PERFORM_ANSWER), ("Робот, поехали", VOICE)])
def test_trip_waits_for_yes(yes):
    ports = talk([going("холл")], ("Робот, поезжай в холл", VOICE), yes, mode=ALWAYS)
    assert ports.said[:2] == [ONE, "Еду."] and ports.rides == ["холл"] and len(ports.asked) == 1


def test_route_is_asked_by_its_places():
    asked = talk([going("холл", "кухня")], ("Робот, объедь холл и кухню", VOICE), mode=ALWAYS)
    assert asked.said == [TWO] and asked.rides == [] and asked.asks_now is not None
    ports = talk([going("холл", "кухня")], ("Робот, объедь холл и кухню", VOICE), ("Робот, поехали", VOICE), mode=ALWAYS)
    assert ports.rides == ["холл", "кухня"]


def test_no_keeps_the_robot_where_it_is():
    ports = talk([going("холл")], ("Робот, поезжай в холл", VOICE), ("нет", PERFORM_ANSWER), mode=ALWAYS)
    assert ports.said == [ONE, "Хорошо, не еду."] and ports.rides == []


def test_do_not_ask_again_said_to_the_question_is_a_yes():
    ports = talk([going("холл")], ("Робот, поезжай в холл", VOICE), ("Робот, да, и больше не переспрашивай", VOICE),
                 mode=ALWAYS)
    assert ports.rides == ["холл"] and ports.confirm.mode == NEVER and ports.said[:2] == [ONE, "Еду."]


@pytest.mark.parametrize("text, after", [
    ("Робот, поезжай в холл, не переспрашивай", ALWAYS), ("Робот, поезжай в холл и больше не переспрашивай", NEVER)])
def test_words_beside_the_request_are_about_this_trip(text, after):
    ports = talk([going("холл")], (text, VOICE), mode=ALWAYS)
    assert ports.said[0] == "Еду." and ports.rides == ["холл"] and ports.confirm.mode == after


def test_task_of_the_operator_has_nobody_to_ask():
    ports = talk([going("холл")], ("поезжай в холл", "operator"), mode=ALWAYS)
    assert ports.rides == ["холл"] and ONE not in ports.said


# --- «не переспрашивай» и ничего не говорили --------------------------------------------------------------------------------


@pytest.mark.parametrize("mode, rides", [("", []), (ALWAYS, []), (NEVER, ["санузел"])])
def test_trip_nobody_asked_for_by_a_verb(mode, rides):
    """rob_box_project#6159: «из санузла тянет, разберись» - ехать надо, но глагола езды нет."""
    ports = talk([going("санузел")], ("Робот, из санузла сигаретами тянет, разберись", VOICE), mode=mode)
    assert ports.rides == rides and bool(ports.asks_now) is not bool(rides)


@pytest.mark.parametrize("mode, names, asks", [
    ("", ("холл", "кухня"), True), ("", ("холл",), False), (NEVER, ("холл", "кухня"), False), (NEVER, ("холл",), False),
    (ALWAYS, ("холл", "кухня"), True), (ALWAYS, ("холл",), True),
])
def test_chat_asks_by_the_same_mode(mode, names, asks):
    ports = talk([going(*names)], ("съезди: " + ", ".join(names), SOURCE_TELEGRAM), mode=mode, agent=kn.TEXT_CHANNEL_AGENT)
    assert (ports.asks_now is not None) is asks and ports.rides == ([] if asks else list(names))
    assert any(text.startswith("Маршрут: ") for text in ports.said) is asks


# --- спросили о самом режиме ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mode, now", [("", "если велели"), (ALWAYS, "всегда спрашиваешь"), (NEVER, "не спрашиваешь")])
def test_question_about_the_mode_goes_to_the_model_with_the_note(mode, now):
    ports = talk([words("Скажи: не переспрашивай.")], ("Робот, а как сделать, чтобы ты не переспрашивал?", VOICE), mode=mode)
    [(messages, _tools)] = ports.asked
    note = messages[-1]["content"].splitlines()[-1]
    assert now in note and "«не переспрашивай»" in note and ports.confirm.told == []


def test_other_words_have_no_note():
    ports = talk([words("Нормально.")], ("Робот, как дела?", VOICE), mode=ALWAYS)
    assert "перед поездкой" not in ports.asked[0][0][-1]["content"]


@pytest.mark.parametrize("mode, text, noted", [
    (ALWAYS, "Робот, поезжай в холл", True), ("", "Робот, поезжай в холл", False), (NEVER, "Робот, поезжай в холл", False),
    (ALWAYS, "Робот, поезжай в холл, не переспрашивай", False),
])
def test_model_is_told_that_the_code_asks(mode, text, noted):
    """Сухой стенд 27.12.2026: помня «всегда спрашивай», модель спрашивала сама - словами, без команды: 6 из 9."""
    ports = talk([going("холл")], (text, VOICE), mode=mode)
    assert (kn.TRIP_ASKED_BY_CODE_NOTE in ports.asked[0][0][-1]["content"]) is noted


@pytest.mark.parametrize("mode, text, judged", [
    (ALWAYS, "Робот, поезжай в холл", True), (ALWAYS, "Робот, поезжай в холл, не переспрашивай", True),
    (ALWAYS, "Робот, поезжай в буфет", True), (NEVER, "Робот, поезжай в холл", True),
    (NEVER, "Робот, поезжай в буфет", False), ("", "Робот, поезжай в холл", False), (ALWAYS, "Робот, как дела?", False)])
def test_question_instead_of_the_trip_is_not_an_answer(mode, text, judged):
    """«Поехать в холл?» словами, без поездки: на «да» роботу не с чем ехать. Судят, когда ехать велели и режим назван;
    буфета на карте нет - «поехать в холл?» по делу: без вопроса робот уехал бы, куда не просили."""
    forms = []

    class Judging(Ports):
        def waypoints(self):
            return ("холл", "кухня")

        async def ask(self, messages, tools, timeout_s):
            forms.append(current_form())
            return await super().ask(messages, tools, timeout_s)

    talk([words("Поехать в холл?")], (text, VOICE), mode=mode, ports=Judging)
    asked = Command(speech="Поехать в холл?")
    result = validate(asked, [*kn.TOOLS_ALWAYS, "navigate_to_waypoint"], form=forms[0])
    assert isinstance(result, Invalid) is judged
    assert not judged or result.reason == kn.VIOLATION_TRIP_QUESTION
    assert not judged or "navigate_to_waypoint" in result.all[0].allowed


def test_question_of_the_model_is_not_its_plan():
    """«Поехать в холл?» рядом с поездкой: вопрос уже задал код, а после «да» план говорит он же."""
    ports = talk([going("холл", speech="Поехать в холл?")], ("Робот, поезжай в холл", VOICE), ("да", PERFORM_ANSWER),
                 mode=ALWAYS)
    assert ports.said[0] == ONE and "Поехать в холл?" not in ports.said and ports.rides == ["холл"]


def test_every_mode_has_its_phrase():
    assert set(kn.TRIP_CONFIRM_PHRASES) == {ALWAYS, NEVER} and set(kn.TRIP_CONFIRM_NOW) == {ALWAYS, NEVER, ""}
    assert all(key in phrases.catalog() for key in kn.TRIP_CONFIRM_PHRASES.values())


# --- ответ на «Поехали?» без имени робота ---------------------------------------------------------------------------------


def heard_after(text, seconds=1.5, places=("холл",)):
    """Чем станет фраза без имени через ``seconds`` после вопроса робота."""
    clock = [100.0]
    session = Session("personality", clock=lambda: clock[0], wake_words=("робот",))
    trip_ask.offer(session, parse({"speech": "Еду.", "actions": [trip(name) for name in places]}), "sp1")
    trip_ask.spoken(session, "sp1", 30)
    clock[0] += seconds
    phrase = Heard(text=text, t=clock[0], source="respeaker", utterance_id="u1")
    return decide_in_session(phrase, Backlog(), ("робот",), session.snapshot)


@pytest.mark.parametrize("text", ["поехали", "Поехали!", "да, давай", "давай поехали", "нет, не надо", "не надо", "да, в холл",
                                  "да", "нет"])
def test_answer_is_heard_without_the_name(text):
    decision = heard_after(text)
    assert isinstance(decision, Addressed) and decision.source == PERFORM_ANSWER and decision.text == text


@pytest.mark.parametrize("text", ["хорошо", "ладно", "давай потом", "поехали обедать", "дай воды", "спасибо"])
def test_words_people_say_to_each_other_are_not_an_answer(text):
    assert isinstance(heard_after(text), NotAddressed)


def test_window_without_the_name_closes():
    assert isinstance(heard_after("поехали", seconds=kn.REPLY_WINDOW_S + kn.IDENTITY_MIC_GRACE_S + 1), NotAddressed)


@pytest.mark.parametrize("text, verdict", [
    ("давай потом", None), ("потом", None), ("да, сначала в холл, потом на кухню", True), ("нет, потом", None)])
def test_later_is_not_now(text, verdict):
    cmd = parse({"actions": [trip("холл"), trip("кухня")]})
    assert trip_ask.answer(text, cmd) is verdict


def test_go_said_to_the_question_of_the_route_drives():
    ports = talk([going("холл", "кухня")], ("Робот, объедь холл и кухню", VOICE), ("поехали", PERFORM_ANSWER), mode=ALWAYS)
    assert ports.said[0] == TWO and ports.rides == ["холл", "кухня"]
