"""Что запланировано, диалог узнаёт из темы владельца списка (``later_registry``, ADR-0182)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from rob_box_dialog.address import (
    ALONE_PHRASE, ASK_REPLY, BACKLOG_PICKUP, COORDINATOR, GREETING_REPLY, HELD, NO_WAKE, PERFORM_ANSWER, SOURCE_OPERATOR, SOURCE_TELEGRAM, VOICE,
    Addressed, NotAddressed)
from rob_box_dialog.backlog import Heard
from rob_box_dialog.later import Later
from rob_box_dialog.later_wait import Seen
from rob_box_dialog_host.later_registry import LaterRegistry

MOSCOW = ZoneInfo("Europe/Moscow")
EVENING = datetime(2026, 12, 27, 19, 40, tzinfo=MOSCOW)


class Pair:
    """Список владельца и реестр диалога: разные узлы, часы одни."""

    def __init__(self, path=""):
        self.now = EVENING.timestamp()
        self.registry = LaterRegistry(MOSCOW, lambda: self.now)
        self.book = Later(str(path), lambda: self.now, MOSCOW, steady=lambda: self.now, tell=self.registry.feed, hears=lambda: True,
                          sees=lambda: True)

    def titles(self, chat=""):
        return [deed.title for deed in self.registry.planned(chat)]


def test_the_list_follows_the_owner():
    pair = Pair()
    assert pair.titles() == []
    pair.book.call({"do": "timer", "when": "5 минут", "what": "для пиццы"})
    pair.book.call({"do": "act", "when": "каждый день в 9 утра", "what": "включи музыку", "promise": "буду включать музыку"})
    pair.now += 120
    assert pair.titles() == ["таймер для пиццы — ещё три минуты", "каждый день в девять утра буду включать музыку"]
    assert [deed.again for deed in pair.registry.planned()] == ["", "каждый день в девять утра"]
    pair.now += 180
    assert len(pair.book.tick()) == 1 and len(pair.titles()) == 1, "таймер прозвенел"
    pair.book.call({"do": "cancel", "what": "музыка"})
    assert pair.titles() == []


def test_the_list_comes_at_once_after_the_restart(tmp_path):
    first = Pair(tmp_path / "later.json")
    first.book.call({"do": "remind", "when": "через час", "what": "про врача"}, chat="telegram:7")
    second = Pair(tmp_path / "later.json")
    assert (second.titles("telegram:7"), second.titles()) == (["через час напомнить про врача"], [])


def test_the_registry_knows_that_somebody_is_waited_for():
    pair = Pair()
    pair.book.call({"do": "timer", "when": "5 минут"})
    assert not pair.registry.waiting()
    pair.book.call({"do": "remind", "when": "когда придёт Маша", "what": "ужин в холодильнике"})
    assert pair.registry.waiting()
    pair.book.met(Seen("Маша", (), 100.0, 0.0))
    assert not pair.registry.waiting() and "уже сделано" in pair.titles()[-1]


@pytest.mark.parametrize("when, waits", [("когда постучат", True), ("когда подниму руку", True), ("когда увидишь кошку", True), ("когда все уйдут", True), ("когда отключу провод", False), ("когда закончится песня", False)])
def test_the_camera_is_asked_about_the_cat_and_not_about_the_plug(when, waits):
    pair = Pair()
    pair.book.call({"do": "act", "when": when, "what": "полай", "promise": "полаю"})
    assert pair.registry.waiting() is waits and len(pair.titles()) == 1


def _party(chat="", what="включи музыку", when="когда я скажу вечеринка"):
    pair = Pair()
    pair.book.call({"do": "act", "when": when, "what": what, "promise": "сделаю"}, chat)
    return pair.registry


@pytest.mark.parametrize("source, asked", [
    (VOICE, "включи музыку"), (SOURCE_TELEGRAM, "включи музыку"), (ALONE_PHRASE, "включи музыку"), (ASK_REPLY, "включи музыку"),
    (GREETING_REPLY, "включи музыку"), (PERFORM_ANSWER, "вечеринка"), (BACKLOG_PICKUP, "вечеринка"), (SOURCE_OPERATOR, "вечеринка"),
])
def test_the_word_turns_into_the_request(source, asked):
    """«Да» на вопрос робота и подхват сказанного раньше - не слово."""
    said = Addressed("вечеринка", source)
    turn = _party().called(said)
    assert turn.text == asked and (asked != "вечеринка" or turn is said)


@pytest.mark.parametrize("reason, listens, text, asked", [
    (NO_WAKE, True, "вечеринка", "включи музыку"), (NO_WAKE, False, "вечеринка", ""), (HELD, True, "вечеринка", ""), (NO_WAKE, True, "какая вечеринка", ""),
])
def test_the_word_is_heard_without_the_name(reason, listens, text, asked):
    """Пока звучит сам робот, это может быть его эхо."""
    aside = NotAddressed(reason)
    turn = _party().called(aside, Heard(text, 1.0, "respeaker", utterance_id="u7"), listens=listens)
    assert (turn.text, turn.source, turn.utterance_id) == (asked, VOICE, "u7") if asked else turn is aside


def test_without_the_name_the_robot_does_not_move():
    registry = _party(what="поезжай в столовую", when="когда я скажу поехали")
    aside, asked = NotAddressed(NO_WAKE), Addressed("поехали", ASK_REPLY)
    assert registry.called(aside, Heard("поехали", 1.0, "respeaker")) is aside and registry.called(asked) is asked
    assert registry.called(Addressed("поехали", VOICE)).text == "поезжай в столовую"


def test_the_message_to_another_robot_is_not_a_word():
    aside = NotAddressed(COORDINATOR)
    assert _party().called(aside, chat="telegram:7") is aside


def test_the_answer_goes_to_the_chat_that_asked():
    registry = _party("telegram:7", "пришли фото", "когда кто-нибудь скажет пожар")
    assert registry.called(NotAddressed(NO_WAKE), Heard("пожар", 1.0, "respeaker")) == Seen("*said пожар")
    assert registry.called(Addressed("пожар", SOURCE_TELEGRAM), chat="telegram:7").text == "пришли фото", "в самом чате - обычный ход"


@pytest.mark.parametrize("line", [None, "", "{", "7", "[7]", "[{}]", '{"kind": "act"}'])
def test_a_broken_line_is_an_empty_list(line):
    pair = Pair()
    pair.book.call({"do": "timer", "when": "5 минут"})
    pair.registry.feed(line)
    assert pair.titles() == []
