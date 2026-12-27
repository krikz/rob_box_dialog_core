"""Стоп, договорённый до конца: «хватит музыки на сегодня», «выключи музыку, на сегодня хватит» (rob_box_project#993).

Приёмка набора №32, 27.12.2026: «выключи музыку, на сегодня хватит» считалась спорным стопом и ждала двух вызовов
модели, 2,2 с. А после «хватит музыки на сегодня» код музыку гасил, но хвост «музыки на сегодня» отдавал модели новой
просьбой. Модель здесь не нужна: кроме стопа, в команде ничего нет.
"""

import asyncio

import pytest
from robot_wake_fixture import ROBOT_WAKE  # тестовый профиль робота
from test_music_off_tier1_4349 import SAID, Ports

from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command
from rob_box_dialog.grammar import Tier1Command, match
from rob_box_dialog.session import MusicStateRef, Session, SessionSnapshot
from rob_box_dialog.turn import Answer, TurnEngine

WAKES = tuple(ROBOT_WAKE)
CLOSED = [
    "выключи музыку на сегодня хватит",
    "выключи музыку, всё, хватит",
    "выключи музыку хватит играть",
    "выруби музыку, хватит",
    "на сегодня хватит",
    "музыки хватит",
    "хватит музыки на сегодня",
    "хватит на сегодня",
    "хватит музыки, спасибо",
    "останови музыку, на сегодня всё",
]
#: Стоп-слово есть, но просят или говорят другое.
NOT_CLOSED = [
    "спой песню про стоп",
    "покажи анимацию стоп",
    "батареи хватит на сегодня",
    "выключи музыку, хватит с меня рекламы",
    "этой музыки не хватит",
    "выключи музыку и помолчи",
]


def _snap(state):
    music = MusicStateRef(state, track_id="a" if state == "playing" else None)
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, wake_words=WAKES, music=music)


def _turn(text, *answers, state="playing"):
    ports = Ports(answers)
    ports.playing = state == "playing"
    session = Session("personality", wake_words=WAKES)
    session.set_music(_snap(state).music)
    asyncio.run(TurnEngine(session, ports, system_prompt="Ты робот.").run(Addressed(text, VOICE, command=text)))
    return ports


@pytest.mark.parametrize("text", CLOSED)
def test_a_stop_said_to_the_end_leaves_nothing_to_the_model(text):
    assert match(f"робот {text}", _snap("playing")) == Tier1Command("stop_all")
    ports = _turn(text)
    assert ports.executed == [("stop_music", {})] and ports.asked == 0
    assert len(ports.said) == 1 and ports.said[0] in SAID


@pytest.mark.parametrize("text", NOT_CLOSED)
def test_a_stop_word_inside_another_phrase_stays_disputed(text):
    command = match(f"робот {text}", _snap("playing"))
    assert command is not None and command.disputed


@pytest.mark.parametrize("text, rest", [
    ("хватит музыки на кухне", "музыки на кухне"),
    ("хватит на сегодня, расскажи анекдот", "расскажи анекдот"),
    ("останови музыку, на сегодня всё, и поезжай на кухню", "поезжай на кухню"),
])
def test_a_new_request_after_the_stop_is_kept(text, rest):
    assert match(f"робот {text}", _snap("playing")) == Tier1Command("stop_all", rest=rest)


def test_without_music_the_model_says_that_nothing_plays():
    ports = _turn("выключи музыку на сегодня хватит", Answer(Command(speech="Сейчас ничего не играет."), "deepseek"),
                  state="idle")
    assert ports.said == ["Сейчас ничего не играет."] and ports.asked == 1


@pytest.mark.parametrize("text", ["выруби музыку", "вырубай её", "музыку выруби"])
def test_cut_the_music_is_one_more_way_to_say_it(text):
    assert match(f"робот {text}", _snap("playing")).kind == "music_off"
    assert match("робот выруби свет", _snap("playing")) is None
