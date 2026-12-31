"""«Расскажи подробно» - рассказ на минуту, а не две фразы (``in_detail``).

Колонка 31.12.2026, 08:40, на «расскажи подробно про Архыз»: «горный посёлок в Карачаево-Черкесии, на реке Большой Зеленчук: там обсерватория
и горнолыжный курорт» - и всё. LLM здесь нет: проверяется, когда модель получает пометку кода, а когда - нет.
"""

import asyncio

import pytest

from rob_box_dialog import in_detail
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import Command, Invalid, parse, validate
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine
from test_backing_ask import Ports  # noqa: E402 - записывающий транспорт


@pytest.mark.parametrize("text", [
    "расскажи подробно про архыз", "Робот, расскажи поподробнее, как работает холодильник", "расскажи во всех подробностях, как делают сыр",
    "расскажи побольше про Байкал", "расскажи нам всё, что знаешь о медведях", "расскажи всё про динозавров", "опиши подробно, что ты видишь",
    "объясни подробно, почему небо голубое", "почему небо голубое, только подробно", "доложи подробно обстановку",
    "а можно поподробнее", "а подробнее?", "давай подробнее", "подробнее про курорт", "хочу подробнее об этом", "ну и поподробнее, пожалуйста",
    "расскажи подробно историю этого замка",
])
def test_a_long_answer_is_asked_for(text):
    assert in_detail.asks(text)


@pytest.mark.parametrize("text", [
    "", "что такое архыз", "расскажи про архыз", "почему небо голубое", "расскажи ещё", "как дела",
    "расскажи коротко про архыз", "расскажи в двух словах, а не подробно", "не надо так подробно", "расскажи без подробностей",
    "не рассказывай подробно", "расскажи покороче, но всё про котов",
    "расскажи сказку поподробнее", "спой песню подробно", "расскажи анекдот побольше",
    "построй подробный маршрут", "нарисуй подробно дракона", "запиши подробно: молоко, хлеб", "сделай побольше", "больше не рассказывай",
    "где подробности, я не вижу", "покажи карту подробнее",
])
def test_an_ordinary_answer_is_enough(text):
    assert not in_detail.asks(text)


def _asked(*texts, answers=(), agent=kn.AGENTS[0], source=VOICE):
    """Последняя реплика хода так, как её получила модель."""
    said = [*answers, *["Хороший вопрос!"] * (len(texts) - len(answers))]
    ports = Ports(*(Answer(Command(speech=words), "stub") for words in said))
    engine = TurnEngine(Session(agent), ports, system_prompt="Ты робот.")

    async def talk():
        for text in texts:
            await engine.run(Addressed(text, source))
            engine.speech_started(f"sp{len(ports.said)}")  # человек её услышал: в окно идёт прозвучавшее
            engine.speech_ended(f"sp{len(ports.said)}", len(ports.said[-1]))

    asyncio.run(talk())
    return ports.asked[-1]


def test_the_model_is_told_to_answer_with_a_story():
    assert _asked("расскажи подробно про Архыз").endswith(f"расскажи подробно про Архыз{in_detail.NOTE}")


def test_ordinary_talk_carries_nothing():
    """Пометка - на одну просьбу: следующий вопрос снова получает короткий ответ."""
    assert in_detail.NOTE not in _asked("что такое Архыз")
    assert in_detail.NOTE not in _asked("расскажи подробно про Архыз", "а где он")


@pytest.mark.parametrize("answer", ["Архыз - горный посёлок. Рассказать подробнее?", "Рассказать о нём побольше?", "Там курорт. Хочешь подробностей?"])
def test_yes_to_its_own_offer_is_the_same_request(answer):
    assert _asked("что такое Архыз", "да", answers=[answer]).endswith(f"да{in_detail.NOTE}")
    assert in_detail.NOTE in _asked("что такое Архыз", "давай, расскажи", answers=[answer])


@pytest.mark.parametrize("answer, reply", [
    ("Архыз - горный посёлок. Поедем туда?", "да"), ("Рассказать подробнее?", "нет"), ("Рассказать подробнее?", "да, и включи музыку"),
    ("Рассказать подробнее? Это долго.", "да"),
])
def test_yes_to_something_else_is_not(answer, reply):
    assert in_detail.NOTE not in _asked("что такое Архыз", reply, answers=[answer])


@pytest.mark.parametrize("source", kn.STOP_SOURCES)
def test_at_a_stop_of_a_route_the_words_are_short(source):
    assert not in_detail.note("расскажи подробно об этом месте", [], kn.AGENTS[0], source)


def test_a_chat_is_answered_with_text():
    """``perform`` чата звучал бы у робота вслух."""
    assert in_detail.NOTE not in _asked("расскажи подробно про Архыз", agent=kn.TEXT_CHANNEL_AGENT, source=SOURCE_TELEGRAM)


def test_the_story_it_asks_for_is_a_valid_command():
    low, high = in_detail.SEGMENTS
    assert kn.SEGMENTS_MIN <= low <= high <= kn.SEGMENTS_MAX and f"{low}-{high}" in in_detail.NOTE
    story = {"perform": {"kind": "tale", "cast": [], "segments": ["Архыз - посёлок в горах. Он стоит на реке."] * low}}
    assert not isinstance(validate(parse(story), ()), Invalid)
