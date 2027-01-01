"""«Сколько будет семью восемь?» — считает код, без модели (``sum_ask``, ADR-0148).

Живой робот 1.01.2027 ответил: «Семьдесят восемь умножить на восемь — шестьсот двадцать четыре».
"""

import asyncio
import random
from fractions import Fraction

import pytest
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 - тестовый профиль робота

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import decide
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.command import Command
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.sum_ask import answer, asked
from rob_box_dialog.turn import SUM_BY_CODE, Answer, TurnEngine

# --- вопрос и ответ -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, said", [
    ("сколько будет семью восемь", "Семью восемь — пятьдесят шесть."),  # так спросили 1.01.2027
    ("а вот сколько будет семью восемь", "Семью восемь — пятьдесят шесть."),
    ("дважды два", "Дважды два — четыре."),
    ("Сколько будет дважды два?", "Дважды два — четыре."),
    ("скажи пожалуйста сколько будет девятью девять", "Девятью девять — восемьдесят один."),
    ("сколько будет восемьюшесть", ""),
    ("сколько будет семь на восемь", "Семь умножить на восемь — пятьдесят шесть."),
    ("сколько будет 7 умножить на 8", "Семь умножить на восемь — пятьдесят шесть."),
    ("сколько будет 7 × 8", "Семь умножить на восемь — пятьдесят шесть."),
    ("сколько будет два плюс два", "Два плюс два — четыре."),
    ("два плюс два сколько будет", "Два плюс два — четыре."),
    ("2+2", "Два плюс два — четыре."),
    ("2+2=", "Два плюс два — четыре."),
    ("сто минус тридцать семь", "Сто минус тридцать семь — шестьдесят три."),
    ("реши пример сто двадцать пять плюс семьдесят пять", "Сто двадцать пять плюс семьдесят пять — двести."),
    ("посчитай двенадцать умножить на двенадцать", "Двенадцать умножить на двенадцать — сто сорок четыре."),
    ("раздели сто на четыре", "Сто разделить на четыре — двадцать пять."),
    ("раздели двадцать на три", "Двадцать разделить на три — шесть, и два в остатке."),
    ("сколько будет семь разделить на два", "Семь разделить на два — три с половиной."),
    ("сколько будет один разделить на два", "Один разделить на два — половина."),
    ("сколько будет три разделить на два", "Три разделить на два — полтора."),
    ("полтора умножить на два", "Полтора умножить на два — три."),
    ("сколько будет две с половиной тысячи плюс пятьсот", "Две тысячи пятьсот плюс пятьсот — три тысячи."),
    ("сколько будет пять минус восемь", "Пять минус восемь — минус три."),
    ("прибавь к пяти три", "Пять плюс три — восемь."),
    ("отними от десяти три", "Десять минус три — семь."),
    ("отними три от десяти", "Десять минус три — семь."),
    ("вычти из ста двадцать", "Сто минус двадцать — восемьдесят."),
    ("из ста вычесть двадцать", "Сто минус двадцать — восемьдесят."),
    ("сложи пять и семь", "Пять плюс семь — двенадцать."),
    ("умножь шесть на семь", "Шесть умножить на семь — сорок два."),
    ("перемножь шесть и семь", "Шесть умножить на семь — сорок два."),
    ("сколько будет две тысячи плюс триста", "Две тысячи плюс триста — две тысячи триста."),
    ("сколько будет тысяча умножить на тысячу", "Тысяча умножить на тысячу — миллион."),
    ("сколько будет 2,5 умножить на 4", "Два с половиной умножить на четыре — десять."),
    ("сколько будет два с половиной умножить на четыре", "Два с половиной умножить на четыре — десять."),
    ("сколько будет пять в квадрате", "Пять умножить на пять — двадцать пять."),
    ("сколько будет два в кубе", "Получается восемь."),
    ("два плюс два умножить на два", "Получается шесть."),  # сначала умножить, как в школе
    ("сколько будет 10 минус 3 минус 2", "Получается пять."),
    ("сколько будет пятнадцать процентов от двух тысяч", "Получается триста."),
    ("15% от 2000", "Получается триста."),
    ("сколько будет три раза по пять", "Три умножить на пять — пятнадцать."),
    ("сколько будет три по пять", "Три умножить на пять — пятнадцать."),
    ("сколько будет 10:2", "Десять разделить на два — пять."),
    ("сколько будет семь разделить на ноль", "На ноль делить нельзя."),
])
def test_a_sum_is_the_whole_phrase(text, said):
    assert answer(text) == said


@pytest.mark.parametrize("text, said", [
    # Проба 01.01.2027: фразы голосом, распознанные колонкой, — Яндекс пишет цифрами, MiniMax — словами и на «вы».
    ("сколько будет семью 8", "Семью восемь — пятьдесят шесть."),
    ("сколько будет дважды 2", "Дважды два — четыре."),
    ("сколько будет 9 9", "Девятью девять — восемьдесят один."),
    ("сколько будет 6 6", "Шестью шесть — тридцать шесть."),
    ("сколько будет 125 + 75", "Сто двадцать пять плюс семьдесят пять — двести."),
    ("раздели 20 на 3", "Двадцать разделить на три — шесть, и два в остатке."),
    ("разделите 20 на 3.", "Двадцать разделить на три — шесть, и два в остатке."),
    ("сколько будет 15% от 2000", "Получается триста."),
    ("сколько будет 15% от двух тысяч?", "Получается триста."),
    ("сколько будет 2,5 умножить на 4", "Два с половиной умножить на четыре — десять."),
])
def test_a_sum_as_the_station_hears_it(text, said):
    assert answer(text) == said


@pytest.mark.parametrize("text", [
    "9 9", "7 30", "сколько будет 7 30", "сколько будет 2 2 2", "сколько будет 1,5 2",
    "", "семь", "сколько", "сколько будет", "восемь девять десять", "два на два", "пять на пять метров",
    "сколько будет стоить билет", "сколько будет времени", "сколько будет семью",
    "семью восемь человек", "пятью минутами позже", "моей семьёй",
    "сколько будет два плюс два яблока", "сколько людей на земле",
    "посчитай до десяти", "посчитай от одного до пяти", "сосчитай до ста", "раздели пиццу на восемь",
    "умножь громкость на два", "прибавь громкость", "прибавь", "отними", "плюс", "сделай на два тише",
    "поставь будильник на семь тридцать", "включи дважды два четыре", "включи песню дважды два четыре",
    "расскажи таблицу умножения", "дважды два равно пять", "дважды два четыре",
    "проедь два метра минус один", "поверни на сорок пять", "двадцать пять плюс",
    "что такое квадрат", "загадай пример", "проверь меня по таблице умножения",
    "10:30", "24/7", "8-800-555-35-35", "01-01-2027", "3х4", "сто двадцать на восемьдесят", "два раза по пять минут",
    "пять плюс", "минус два", "плюс два",
])
def test_other_phrases_are_left_to_the_model(text):
    assert asked(text) is None and answer(text) == ""


@pytest.mark.parametrize("text, typed", [
    ("сколько будет семью восемь", "7 × 8 = 56"),
    ("1250*4", "1 250 × 4 = 5 000"),
    ("сколько будет 22 разделить на 7", "22 ÷ 7 ≈ 3,14"),
    ("7 / 2", "7 ÷ 2 = 3,5"),
    ("5-8=", "5 − 8 = −3"),
    ("2+2*2", "2 + 2 × 2 = 6"),
    ("10/0=", "На ноль делить нельзя."),
])
def test_the_chat_gets_digits(text, typed):
    assert answer(text, digits=True) == typed


def test_what_the_voice_cannot_say_goes_to_the_model():
    """Две целых и восемьсот пятьдесят семь тысячных вслух — не ответ."""
    assert answer("сколько будет два с половиной разделить на семь") == ""
    assert answer("сколько будет 999999999999 умножить на 999999999999") == ""


def test_words_and_digits_count_the_same():
    """Числа словами и цифрами — один ответ, и он верен: пятьсот случайных примеров."""
    dice = random.Random(2027)
    signs = {"плюс": lambda a, b: a + b, "минус": lambda a, b: a - b, "умножить на": lambda a, b: a * b}
    for _ in range(500):
        first, second = (dice.choice((dice.randrange(1, 21), dice.randrange(1, 1000), dice.randrange(1, 20000)))
                         for _ in range(2))
        name, count = dice.choice(sorted(signs.items(), key=lambda item: item[0]))
        by_digits = f"сколько будет {first} {name} {second}"
        said = answer(by_digits)
        in_words = said.split(" — ")[0]
        assert answer(f"сколько будет {in_words}") == said, by_digits
        task = asked(by_digits)
        assert task is not None and task.numbers == (Fraction(first), Fraction(second))
        assert answer(f"{said.split(' — ')[1].rstrip('.')} плюс ноль", digits=True).split(" = ")[1].replace(
            " ", "").replace("−", "-") == str(count(first, second)), by_digits


def test_the_times_table_is_right():
    table = {"дважды": 2, "трижды": 3, "четырежды": 4, "пятью": 5, "шестью": 6, "семью": 7, "восемью": 8, "девятью": 9}
    numbers = "один два три четыре пять шесть семь восемь девять десять".split()
    for word, first in table.items():
        for second, name in enumerate(numbers, 1):
            assert answer(f"{word} {name}", digits=True) == f"{first} × {second} = {first * second}"


def test_the_phrases_are_in_the_catalog():
    assert {key for key in phrases.catalog() if key.startswith("sum.")} == {
        "sum.is", "sum.total", "sum.written", "sum.by_zero"}


# --- ход ------------------------------------------------------------------------------------------------------------


class Ports:
    """Записывающий транспорт хода."""

    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(list(messages))
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed.append([action.tool for action in actions])
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, action.tool, kn.TOOL_CLASSES[action.tool],
                             "done", None, {}) for n, action in enumerate(actions)]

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


def _turn(text, ports, agent="personality"):
    heard = Heard(text=text, t=100.0, source="respeaker", doa_deg=None, person_ref="", voice_s=0.0, faces=frozenset())
    return asyncio.run(TurnEngine(Session(agent), ports, system_prompt="Ты робот.").run(
        decide(heard, Backlog(), list(ROBOT_WAKE))))


@pytest.mark.parametrize("text", [
    "робот сколько будет семью восемь",
    "а вот робот сколько будет семью восемь",
    "сколько будет робот семью восемь",
    "сколько будет семью восемь робот",
    "робот сколько будет семью восемь робот",
])
def test_a_sum_is_counted_without_the_model(text):
    ports = Ports()
    done = _turn(text, ports)
    assert ports.asked == [] and ports.executed == []
    assert ports.said == ["Семью восемь — пятьдесят шесть."]
    assert (done.stage, done.status, done.reason, done.llm_calls) == ("done", "finished", SUM_BY_CODE, 0)


@pytest.mark.parametrize("text, said", [
    ("робот прибавь к пяти три", "Пять плюс три — восемь."),
    ("робот отними от десяти три", "Десять минус три — семь."),
    ("робот умножь шесть на семь", "Шесть умножить на семь — сорок два."),
    ("робот раздели двадцать на три", "Двадцать разделить на три — шесть, и два в остатке."),
    ("робот посчитай сто минус тридцать семь", "Сто минус тридцать семь — шестьдесят три."),
])
def test_the_words_of_a_sum_are_no_other_command(text, said):
    ports = Ports()
    _turn(text, ports)
    assert ports.asked == [] and ports.executed == [] and ports.said == [said]


def test_the_chat_is_told_in_digits():
    ports = Ports()
    _turn("робот сколько будет семью восемь", ports, agent=kn.TEXT_CHANNEL_AGENT)
    assert ports.asked == [] and ports.said == ["7 × 8 = 56"]


def test_a_request_beside_the_sum_goes_to_the_model():
    ports = Ports([Answer(Command(speech="Четыре. Включаю."), "stub")])
    _turn("робот сколько будет дважды два и включи клубняк", ports)
    assert len(ports.asked) == 1 and ports.said == ["Четыре. Включаю."]
