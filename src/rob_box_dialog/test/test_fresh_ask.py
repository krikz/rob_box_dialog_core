"""Погода, новости и курс: код читает их до модели, и на ответ хватает одного её вызова."""

import asyncio
import json

import pytest

from robot_wake_fixture import ROBOT_WAKE

from rob_box_core import news, rates, weather
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import Backlog, Heard, decide
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.fresh_ask import TOOL, fresh_asked
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine

FOUND = {"query": "какая завтра погода", "backend": "open-meteo", "results": [
    {"title": "Прогноз погоды: Москва", "body": "завтра, пн 28.12: от минус 2 до минус 1, мелкий снег", "url": "u"}]}


@pytest.mark.parametrize("text, query", [
    ("какая завтра погода", "какая завтра погода"),
    ("что там с погодой", "что с погодой"),
    ("Подскажи, пожалуйста, погоду на завтра?", "погоду на завтра"),
    ("какая погода в Нижнем Новгороде на выходных", "какая погода в нижнем новгороде на выходных"),
    ("какая погода будет в Ростове-на-Дону завтра", "какая погода будет в ростове-на-дону завтра"),
    ("будет ли завтра дождь", "погода будет завтра дождь"),
    ("сколько градусов на улице", "погода сколько градусов на улице"),
    ("брать ли зонт", "погода брать зонт"),
    ("какие сегодня новости", "какие сегодня новости"),
    ("расскажи новости спорта", "новости спорта"),
    ("что нового в мире", "что нового в мире"),
    ("а курс евро?", "курс евро"),
    ("сколько стоит биткоин", "сколько стоит биткоин"),
])
def test_the_whole_phrase_is_a_question_about_something_fresh(text, query):
    assert fresh_asked(text) == query
    assert weather.asked(query) is not None or news.asked(query) or rates.asked(query, 2026)  # источник его узнает


@pytest.mark.parametrize("text", [
    "", "какая погода в Казани и расскажи анекдот", "погода сегодня отличная", "на улице хорошая погода",
    "какая погода была вчера", "спой песню про погоду", "сделай погоду получше", "у меня температура сегодня",
    "какая температура кипения воды", "включи дождь", "расскажи сказку про снег", "что случилось", "что нового",
    "какие у тебя новости", "новости Илона Маска", "сколько стоит айфон", "прогноз курса доллара на год",
    "поставь будильник на завтра", "который час",
])
def test_other_phrases_are_left_to_the_model(text):
    assert fresh_asked(text) == ""


class Ports:
    """Записывающий транспорт хода; ``data`` — что ответил поиск, ``None`` — он отказал."""

    def __init__(self, answers, data=FOUND, on_execute=lambda: None):
        self.answers, self.data, self.on_execute = list(answers), data, on_execute
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([message["content"] for message in messages if isinstance(message, dict)])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [(action.tool, dict(action.args)) for action in actions]
        self.on_execute()
        status, reason = ("done", None) if self.data else ("rejected", "search_unavailable")
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, action.tool, kn.TOOL_CLASSES[action.tool],
                             status, reason, self.data or {}) for n, action in enumerate(actions)]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how, keep_backing=False):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return None


def _turn(text, ports, session=None):
    heard = Heard(text=text, t=100.0, source="respeaker", doa_deg=None, person_ref="", voice_s=0.0, faces=frozenset())
    session = session or Session("personality", owners=("speech", "web"))
    return asyncio.run(TurnEngine(session, ports, system_prompt="Ты робот.").run(
        decide(heard, Backlog(), list(ROBOT_WAKE))))


def _said(speech):
    return Answer(Command(speech=speech), "stub")


@pytest.mark.parametrize("text", ["робот какая завтра погода", "мы тут спорим робот какая завтра погода"])
def test_the_model_is_asked_once_with_the_forecast_before_it(text):
    ports = Ports([_said("Завтра от минус двух до минус одного, снег.")])
    done = _turn(text, ports)
    assert ports.executed == [(TOOL, {"query": "какая завтра погода"})]
    assert done.llm_calls == 1 and ports.said == ["Завтра от минус двух до минус одного, снег."]
    row, = json.loads(ports.asked[0][-1])[kn.QUERY_RESULTS_FIELD]
    assert row["tool"] == TOOL and row["status"] == "done" and row["data"] == FOUND


def test_the_model_hears_of_the_refusal_too():
    ports = Ports([_said("Прогноз сейчас не отвечает.")], data=None)
    done = _turn("робот какая завтра погода", ports)
    assert done.llm_calls == 1 and ports.said == ["Прогноз сейчас не отвечает."]
    assert json.loads(ports.asked[0][-1])[kn.QUERY_RESULTS_FIELD][0]["reason"] == "search_unavailable"


def test_the_model_may_still_look_for_something_else():
    more = Command(actions=(ToolCall(TOOL, {"query": "погода в Казани"}),))
    ports = Ports([Answer(more, "stub"), _said("Готово.")])
    assert _turn("робот какая завтра погода", ports).llm_calls == 2
    assert [args["query"] for _tool, args in ports.executed] == ["какая завтра погода", "погода в Казани"]


@pytest.mark.parametrize("text, owners", [
    ("робот какая погода в Казани и расскажи анекдот", ("speech", "web")),
    ("робот какая завтра погода", ("speech",)),  # поиска у продукта нет
])
def test_nothing_is_read_before_the_model(text, owners):
    ports = Ports([_said("Ладно.")])
    _turn(text, ports, Session("personality", owners=owners))
    assert ports.executed == [] and len(ports.asked) == 1


def test_a_turn_cancelled_while_reading_is_silent():
    session = Session("personality", owners=("speech", "web"))
    ports = Ports([_said("Поздно.")], on_execute=session.replace_epoch)
    done = _turn("робот какая завтра погода", ports, session)
    assert done.status == "cancelled" and ports.asked == [] and ports.said == []
