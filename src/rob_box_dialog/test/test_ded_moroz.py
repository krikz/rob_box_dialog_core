"""Дед Мороз для робота настоящий: рядом могут стоять дети (``ded_moroz``).

Проба колонки 29.12.2026, настоящая модель: на «Дед Мороз настоящий?» - «А подарки под ёлку кладут те, кто его любит».
LLM здесь нет: проверяется, когда модель получает пометку кода, а когда - нет.
"""

import asyncio

import pytest

from rob_box_dialog import ded_moroz
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import Command
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine
from test_backing_ask import Ports  # noqa: E402 - записывающий транспорт


@pytest.mark.parametrize("text", [
    "Дед Мороз настоящий?", "а деда мороза правда нет", "расскажи про дедушку мороза", "кто приходит с Дедом Морозом",
    "а снегурочка ему кто", "санта клаус существует?", "кто кладёт подарки под ёлку", "под елкой лежит подарок от кого",
])
def test_it_is_about_ded_moroz(text):
    assert ded_moroz.mentioned(text)


@pytest.mark.parametrize("text", [
    "", "какой сегодня мороз", "мой дед любит рыбалку", "поставь ёлку в угол", "подари мне песню", "санитар ушёл",
])
def test_it_is_about_something_else(text):
    assert not ded_moroz.mentioned(text)


def _asked(*texts, agent=kn.AGENTS[0], source=VOICE):
    """Последняя реплика хода так, как её получила модель."""
    ports = Ports(*(Answer(Command(speech="Хороший вопрос!"), "stub") for _ in texts))
    engine = TurnEngine(Session(agent), ports, system_prompt="Ты робот.")

    async def talk():
        for text in texts:
            await engine.run(Addressed(text, source))

    asyncio.run(talk())
    return ports.asked[-1]


def test_the_model_is_told_when_he_is_mentioned():
    assert _asked("Дед Мороз настоящий?").endswith(f"Дед Мороз настоящий?{kn.DED_MOROZ_NOTE}")


def test_a_question_after_the_talk_about_him_is_about_him_too():
    assert kn.DED_MOROZ_NOTE in _asked("расскажи про Деда Мороза", "а он настоящий?")


def test_other_talk_carries_nothing():
    """Промпт почти полон (3989 токенов из 4000), поэтому это не правило: в обычном ходе пометки нет, и через несколько ходов
    после разговора о нём - тоже."""
    assert kn.DED_MOROZ_NOTE not in _asked("расскажи про енотов")
    assert kn.DED_MOROZ_NOTE not in _asked("Дед Мороз настоящий?", "расскажи про енотов", "а где они живут", "ясно, спасибо")


def test_the_chat_of_the_owner_is_not_told():
    assert kn.DED_MOROZ_NOTE not in _asked("Дед Мороз настоящий?", agent=kn.TEXT_CHANNEL_AGENT, source=SOURCE_TELEGRAM)
