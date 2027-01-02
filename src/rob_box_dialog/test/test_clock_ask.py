"""«Который час?» и «какое завтра число?» — ответ кодом, без модели (``clock_ask``, ADR-0148).

Живой робот 26.12.2026: 22 ответа модели на «который час», каждый — два вызова и 1,7–2,8 с.
"""

import asyncio

import pytest
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 - тестовый профиль робота

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import decide
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.clock_ask import TOOL, ClockAsk, clock_answer, clock_asked, day_word, moment_told
from rob_box_dialog.command import Command
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import CLOCK_BY_CODE, Answer, TurnEngine

TIME = ClockAsk(time=True)
#: Данные тула робота (``GetCurrentTimeTool``): 26 декабря 2026, суббота, 20:40.
CLOCK = {"time": "20:40", "date": "26 декабря 2026", "weekday": "суббота", "period": "вечер",
         "iso": "2026-12-26T20:40:16+03:00", "timezone": "Europe/Moscow", "formatted_time": "двадцать сорок"}
MESSAGE = "Сейчас двадцать сорок, суббота, 26 декабря."


# --- вопрос ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, asked", [
    ("который сейчас час", TIME),  # так спрашивали 26.12.2026
    ("сколько сейчас времени", TIME),
    ("Сколько время?", TIME),
    ("а сколько сейчас часов", TIME),
    ("не подскажешь, который час?", TIME),
    ("скажи время", TIME),
    ("скажи точное время", TIME),
    ("скажи пожалуйста сколько там времени", TIME),
    ("какое сегодня число", ClockAsk(day="сегодня")),
    ("какое число", ClockAsk(day="сегодня")),
    ("какой сегодня день недели?", ClockAsk(day="сегодня")),
    ("какое завтра число", ClockAsk(day="завтра")),
    ("какой день был вчера", ClockAsk(day="вчера")),
    ("что сегодня за день", ClockAsk(day="сегодня")),
    ("подскажи число", ClockAsk(day="сегодня")),
    ("скажи дату", ClockAsk(day="сегодня")),
    ("а послезавтра какое число", ClockAsk(day="послезавтра")),
    ("какое сегодня число и какой день недели", ClockAsk(day="сегодня")),
    ("который час и какое сегодня число", ClockAsk(time=True, day="сегодня")),
    ("какое сегодня число и сколько времени", ClockAsk(time=True, day="сегодня")),
    ("время сколько", TIME),  # так спросили колонку 2.01.2027 - дважды
    ("а времени сейчас сколько", TIME),
    ("час который", TIME),
    ("какой сейчас час", TIME),
    ("сколько там натикало", TIME),
    ("число какое сегодня", ClockAsk(day="сегодня")),
    ("а день завтра какой", ClockAsk(day="завтра")),
    ("день недели какой", ClockAsk(day="сегодня")),
    ("число какое и времени сколько", ClockAsk(time=True, day="сегодня")),
])
def test_a_question_about_the_clock_is_the_whole_phrase(text, asked):
    assert clock_asked(text) == asked


@pytest.mark.parametrize("text", [
    "", "время", "час", "сегодня", "который", "число", "скажи число от одного до десяти", "что за день рождения",
    "который сейчас час включи клубняк",
    "сколько времени ехать до кухни",
    "сколько времени осталось",
    "сколько время варить яйца",
    "какое сейчас время года",
    "который час в токио",
    "который час был вчера",
    "какой день самый длинный",
    "какой сегодня праздник",
    "какой сегодня день рождения",
    "какое число пи",
    "какое число загадал",
    "какой день был завтра и вчера",
    "поставь таймер на час",
    "скажи время прибытия",
    "что ты делал сегодня",
    "время сколько осталось",
    "день какой хороший",
    "какой час прибытия",
    "сколько натикало на счетчике",
])
def test_other_phrases_are_left_to_the_model(text):
    assert clock_asked(text) is None


# --- ответ ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("asked, said, typed", [
    (TIME, "Сейчас двадцать сорок.", "Сейчас 20:40."),
    (ClockAsk(day="сегодня"), "Сегодня суббота, двадцать шестое декабря.", "Сегодня суббота, 26 декабря."),
    (ClockAsk(day="завтра"), "Завтра воскресенье, двадцать седьмое декабря.", "Завтра воскресенье, 27 декабря."),
    (ClockAsk(day="послезавтра"), "Послезавтра понедельник, двадцать восьмое декабря.",
     "Послезавтра понедельник, 28 декабря."),
    (ClockAsk(day="вчера"), "Вчера была пятница, двадцать пятое декабря.", "Вчера была пятница, 25 декабря."),
    (ClockAsk(day="позавчера"), "Позавчера был четверг, двадцать четвёртое декабря.",
     "Позавчера был четверг, 24 декабря."),
    (ClockAsk(time=True, day="сегодня"), "Сейчас двадцать сорок. Сегодня суббота, двадцать шестое декабря.",
     "Сейчас 20:40. Сегодня суббота, 26 декабря."),
])
def test_the_answer_is_only_what_was_asked(asked, said, typed):
    assert clock_answer(asked, CLOCK) == said
    assert clock_answer(asked, CLOCK, digits=True) == typed


def test_the_model_is_told_what_day_it_is():
    """27.12.2026: на «какой сегодня праздник» модель искала «3 ноября» — дату прошлой выдачи поиска."""
    from datetime import datetime

    from rob_box_dialog.context import build_context

    now = moment_told(datetime(2026, 12, 27, 9, 5))
    assert now == "воскресенье, 27 декабря 2026, 09:05"
    snapshot = build_context({"speaker": {"name": None}, "now": now}).splitlines()
    assert snapshot[1] == f"  <now>{now}</now>"


def test_tomorrow_crosses_the_year():
    last_day = {**CLOCK, "iso": "2026-12-31T23:59:00+03:00"}
    assert clock_answer(ClockAsk(day="завтра"), last_day) == "Завтра пятница, первое января."
    assert clock_answer(ClockAsk(day="вчера"), {**CLOCK, "iso": "2026-03-01T00:01:00+03:00"}) == (
        "Вчера была суббота, двадцать восьмое февраля.")


def test_every_day_of_a_month_has_a_name():
    names = [day_word(day) for day in range(1, 32)]
    assert len(set(names)) == 31
    assert (names[0], names[19], names[20], names[29], names[30]) == (
        "первое", "двадцатое", "двадцать первое", "тридцатое", "тридцать первое")


@pytest.mark.parametrize("data", [{}, {"iso": "вчера"}, {"time": ""}])
def test_no_data_is_no_answer(data):
    assert clock_answer(TIME, data) is None
    assert clock_answer(ClockAsk(day="сегодня"), data) is None


def test_the_phrases_are_in_the_catalog():
    assert {key for key in phrases.catalog() if key.startswith("clock.")} == {
        "clock.time", "clock.today", "clock.tomorrow", "clock.after_tomorrow", "clock.yesterday",
        "clock.before_yesterday"}


# --- ход ------------------------------------------------------------------------------------------------------------


class Ports:
    """Записывающий транспорт хода; ``data`` — ответ часов, ``None`` — часы отказали."""

    def __init__(self, data=CLOCK, answers=()):
        self.data, self.answers = data, list(answers)
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(list(messages))
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed.append([(action.tool, dict(action.args)) for action in actions])
        status = "failed" if self.data is None else "done"
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, action.tool, kn.TOOL_CLASSES[action.tool],
                             status, None, self.data or {}) for n, action in enumerate(actions)]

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


def _turn(text, ports, agent="personality", owners=OWNERS):
    heard = Heard(text=text, t=100.0, source="respeaker", doa_deg=None, person_ref="", voice_s=0.0, faces=frozenset())
    session = Session(agent, owners=owners)
    return asyncio.run(TurnEngine(session, ports, system_prompt="Ты робот.").run(
        decide(heard, Backlog(), list(ROBOT_WAKE))))


@pytest.mark.parametrize("text", [
    "робот который сейчас час",
    "ну вот мы сидели и решили спросить робокс робокс сколько сейчас времени",  # живая фраза 26.12.2026 13:20 UTC
    "робот который час я спрашиваю робот",  # марафон 1.01.2027, n507: имя в конце повторили - время сказала модель
])
def test_the_time_is_told_without_the_model(text):
    ports = Ports()
    done = _turn(text, ports)
    assert ports.asked == [] and ports.executed == [[(TOOL, {})]]
    assert ports.said == ["Сейчас двадцать сорок."]
    assert (done.stage, done.status, done.reason, done.llm_calls) == ("done", "finished", CLOCK_BY_CODE, 0)


def test_the_chat_gets_digits():
    ports = Ports()
    _turn("робот который сейчас час", ports, agent=kn.TEXT_CHANNEL_AGENT)
    assert ports.asked == [] and ports.said == ["Сейчас 20:40."]


def test_another_product_answers_with_the_words_of_its_own_tool():
    """У колонки тул свой: нет наших полей — говорится его фраза."""
    ports = Ports({kn.TOOL_MESSAGE_FIELD: MESSAGE})
    _turn("робот какое сегодня число", ports)
    assert ports.asked == [] and ports.said == [MESSAGE]


def test_a_silent_clock_leaves_the_question_to_the_model():
    ports = Ports(None, [Answer(Command(speech="Часы не отвечают."), "stub")])
    _turn("робот который сейчас час", ports)
    assert len(ports.asked) == 1 and ports.said == ["Часы не отвечают."]


def test_a_second_request_beside_goes_to_the_model():
    ports = Ports(answers=[Answer(Command(speech="Двадцать сорок. Включаю."), "stub")])
    _turn("робот который сейчас час и включи клубняк", ports)
    assert len(ports.asked) == 1 and ports.executed == []


def test_an_agent_without_the_clock_goes_to_the_model():
    without = tuple(owner for owner in OWNERS if owner != "clock")
    ports = Ports(answers=[Answer(Command(speech="Не знаю."), "stub")])
    _turn("робот который сейчас час", ports, owners=without)
    assert len(ports.asked) == 1 and ports.executed == []
