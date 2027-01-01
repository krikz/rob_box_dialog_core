"""Детские словечки: «я тебя могну» - не «не знаю такого слова» (``slang``, ``data/slang.txt``).

Колонка, 01.01.2027: на «я тебя могну» модель ответила «не знаю такого слова», на «сикс севен» - посчитала дальше. LLM здесь нет:
проверяется, что код узнаёт словечко, не путает его с обычным словом и что именно получает модель.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import slang
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.command import Command
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine
from test_backing_ask import Ports  # noqa: E402 - записывающий транспорт

WAKES = ("игорёк",)


@pytest.mark.parametrize("text, word", [
    ("Я тебя могну!", "могну"), ("Игорёк, я тебя замогаю", "замогаю"), ("он меня замогал", "замогал"),
    ("Игорёк, шесть семь!", "шесть семь"), ("сикс-севен", "сикс севен"), ("Шесть, семь, шесть, семь!", "шесть семь шесть семь"),
    ("ну это база", "это база"), ("минус аура тебе", "аура"), ("Ты сигма?", "сигма"), ("это НЕ Муся", "это не муся"),
    ("такие дела, собачка", "такие дела собачка"), ("а ты пчёлок уважаешь?", "пчелок уважаешь"), ("ну ты и кринжанул", "кринжанул"),
    ("Имбово!", "имбово"), ("бомбардиро крокодило", "бомбардиро крокодило"), ("расскажи лор", "расскажи лор"),
])
def test_it_knows_the_word(text, word):
    assert [said for said, _ in slang.heard(text, WAKES)] == [word]


@pytest.mark.parametrize("text", [
    "", "я могу", "ты мог бы помочь", "помогаешь маме?", "не могла бы ты спеть", "это база данных", "база", "поезжай на базу",
    "сколько будет шесть на семь", "шесть семь восемь", "разбуди в шесть семь минут", "поставь будильник на 6 7", "имбирный чай",
    "моргни фарами", "магнум в холодильнике", "в магазин", "где находится Чад", "заяц хрумкает морковку", "смогу ли я",
])
def test_an_ordinary_word_is_not_slang(text):
    assert slang.heard(text, WAKES) == []


def _asked(*texts, agent=kn.AGENTS[0], source=VOICE):
    """Последняя реплика хода так, как её получила модель."""
    ports = Ports(*(Answer(Command(speech="Ого!"), "stub") for _ in texts))
    engine = TurnEngine(Session(agent), ports, system_prompt="Ты робот.")

    async def talk():
        for text in texts:
            await engine.run(Addressed(text, source))

    asyncio.run(talk())
    return ports.asked[-1]


def test_the_model_is_told_what_it_is_and_how_they_answer():
    told = _asked("я тебя могну")
    assert "я тебя могну [детские словечки: «могну» - превзойти, затмить" in told
    assert "прими вызов" in told and "сам слово не объясняй" in told


def test_asked_what_it_means_it_explains():
    told = _asked("что такое сигма?")
    assert "«сигма» - невозмутимый одиночка" in told and "объясни просто" in told
    assert "как ответить" not in told


def test_what_does_it_mean_is_about_the_word_just_said():
    assert "«могну» - превзойти" in _asked("я тебя могну", "а что это значит?")
    assert "детские словечки" not in _asked("расскажи про енотов", "а что это значит?")


def test_asked_about_trends_it_gets_a_few_that_are_in_fashion():
    told = _asked("какие сейчас мемы?")
    assert "сейчас в ходу" in told and told.count("» - ") == slang.MOST_TRENDS


def test_two_words_at_most():
    told = _asked("это имба, а не кринж, ты сигма, плюс аура")
    assert "«имба»" in told and "«кринж»" in told
    assert "«сигма»" not in told and "«аура»" not in told


def test_other_talk_carries_nothing():
    """Пометка - не правило промпта: в обычном ходе её нет, и сразу после словечка - тоже."""
    assert "детские словечки" not in _asked("расскажи про енотов")
    assert "детские словечки" not in _asked("я тебя могну", "ладно, расскажи про енотов")


def test_the_chat_of_the_owner_is_not_told():
    assert "детские словечки" not in _asked("я тебя могну", agent=kn.TEXT_CHANNEL_AGENT, source=SOURCE_TELEGRAM)


def test_every_line_of_the_file_reads_and_is_found_by_its_first_form():
    rows = slang.sayings()
    assert len(rows) > 30
    for row in rows:
        assert slang.heard(row.name, WAKES), row.name
        assert max(len(row.what), len(row.manner)) < 160, f"«{row.name}»: это пометка к реплике, а не статья"


@pytest.mark.parametrize("line", ["могну | превзойти", "могну | превзойти | прими | вызов", " | превзойти | прими", "* | всё | что угодно"])
def test_a_crooked_line_is_an_error_with_its_number(line):
    with pytest.raises(ValueError, match="slang.txt:2"):
        slang.parsed(f"# словечки\n{line}\n")
