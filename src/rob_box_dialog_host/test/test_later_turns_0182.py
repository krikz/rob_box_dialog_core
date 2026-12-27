"""Дела на потом у хоста (``later_turns``, ADR-0182): когда звучит напоминание и когда робот берётся за просьбу."""

import asyncio
from types import SimpleNamespace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.later import Due, Planned
from rob_box_dialog_host import later_turns
from rob_box_dialog_host.later_turns import ACT_WAIT_S, AGAIN_S, LaterTurns

KETTLE = Due("remind", "выключить чайник", "Напоминаю: выключить чайник.")
TRIP = Due("act", "поезжай в столовую", asked_at="19:40")


class Host:
    """Робот, который занят до :attr:`free_at`; часы идут, только когда хост ждёт."""

    def __init__(self, free_at=0.0, frame="", plans=(), arrives_at=0.0):
        self.now, self.free_at, self.frame, self.turns, self.log = 0.0, free_at, frame, [], []
        ports = SimpleNamespace(planned=lambda: plans)
        snapshot = SimpleNamespace(top=lambda kind: "кадр" if kind == self.frame else None)
        self.engine = SimpleNamespace(log=SimpleNamespace(performing=lambda: self.now < self.free_at), sounding={}, chains={},
                                      _clock=lambda: self.now, _ports=ports, session=SimpleNamespace(snapshot=snapshot))
        self.chats = SimpleNamespace(run=self.chat)
        self.later = LaterTurns(lambda: self.engine, self.turn, self.chats, self.log.append, lambda: self.now, self.sleep,
                                lambda: self.now < arrives_at)

    async def turn(self, addressed):
        self.turns.append((self.now, addressed.source, addressed.text or addressed.later))

    async def chat(self, chat_id, addressed):
        self.turns.append((chat_id, addressed.source, addressed.text or addressed.later))

    async def sleep(self, seconds):
        self.now += seconds
        await asyncio.sleep(0)

    def go(self, *deeds):
        async def main():
            await asyncio.gather(*(self.later.work(due) for due in deeds))

        asyncio.run(main())
        return self.turns


def test_a_reminder_nobody_answered_is_said_twice():
    assert Host().go(KETTLE) == [(0.0, kn.LATER_SAY_SOURCE, "Напоминаю: выключить чайник."),
                                 (AGAIN_S, kn.LATER_SAY_SOURCE, "Напоминаю: выключить чайник.")]


@pytest.mark.parametrize("answer, times", [
    ("", 1), ("спасибо", 1), ("ага, уже иду", 1), ("а вчера мы хорошо посидели у костра", 2), ("подай ключ на десять", 2)])
def test_the_person_heard_it_and_it_is_not_repeated(answer, times):
    """Пусто - человек обратился к роботу по имени; остальное - слова мимо него."""
    host = Host()

    async def main():
        work = asyncio.ensure_future(host.later.work(KETTLE))
        while not host.turns:
            await asyncio.sleep(0)
        host.now += 1.0
        host.later.overheard(answer) if answer else host.later.heard()
        await work

    asyncio.run(main())
    assert len(host.turns) == times


def test_a_reminder_waits_for_the_end_of_the_song_but_not_too_long():
    assert Host(free_at=20.0).go(KETTLE)[0][0] == 20.0
    assert Host(free_at=500.0).go(KETTLE)[0][0] == later_turns.SAY_WAIT_S


def test_a_reminder_does_not_take_the_window_of_the_answer():
    """Робот спросил и ждёт ответа без имени: напоминание - после, иначе «да» ушло бы в никуда."""
    host = Host(frame=kn.ASK_REPLY_SCENE)

    async def main():
        work = asyncio.ensure_future(host.later.work(KETTLE))
        for _ in range(8):
            await asyncio.sleep(0)
        assert host.turns == []
        host.frame = ""
        await work

    asyncio.run(main())
    assert len(host.turns) == 2


def test_the_request_waits_for_the_free_robot():
    assert Host(free_at=120.0).go(TRIP) == [(120.0, kn.LATER_SOURCE, "поезжай в столовую")]
    assert Host(arrives_at=50.0).go(TRIP)[0][0] == 50.0, "робот едет по слову из чата"


@pytest.mark.parametrize("host, said", [
    (Host(free_at=ACT_WAIT_S + 60), "Был занят и не сделал: поезжай в столовую."),
    (Host(frame="OperatorHold"), "Был занят и не сделал: поезжай в столовую."),
    (Host(frame="Silence"), ""),  # просили молчать
    (Host(free_at=ACT_WAIT_S + 60, plans=(Planned("каждый час поеду в столовую", "каждый час", TRIP.text),)), ""),
])
def test_what_was_not_done_is_told(host, said):
    turns = host.go(TRIP)
    assert [text for _, _, text in turns] == ([said] if said else []) and "пропускаю" in host.log[0]


def test_the_same_request_waits_only_once():
    """«Каждые десять минут объезжай этаж», а робот объезжает дольше: второй раз не копится."""
    host = Host(free_at=30.0)
    assert len(host.go(TRIP, TRIP)) == 1 and "пропускаю" in host.log[0]


def test_why_the_robot_did_not_go_is_said_once():
    held = Due("act", "поезжай в столовую", "Мне пора ехать, а я на зарядке.")
    assert Host(free_at=20.0).go(held) == [(20.0, kn.LATER_SAY_SOURCE, "Мне пора ехать, а я на зарядке.")]


@pytest.mark.parametrize("due, before", [(TRIP, 0), (KETTLE, 0), (KETTLE, 1)])
def test_the_checks_end_and_their_deeds_are_not_done(due, before):
    """Со стенда просили поехать, робот был занят, а стенд выключили: в бою он с места не трогается."""
    host = Host(free_at=0.0 if before else 50.0)

    async def main():
        work = asyncio.ensure_future(host.later.work(due))
        while len(host.turns) < before or host.now < 5.0:
            await asyncio.sleep(0)
        host.later.forget()
        await work

    asyncio.run(main())
    assert len(host.turns) == before and "в другом режиме" in host.log[-1]
    assert len(host.go(due)) > before, "новое дело - уже в новом режиме"


def test_what_was_asked_in_the_chat_comes_to_the_chat():
    host = Host()
    said = host.go(Due("remind", "чай", "Напоминаю: чай.", "telegram:7"), Due("act", "включи музыку", "", "telegram:7", "19:40"))
    assert said == [(7, kn.LATER_SAY_SOURCE, "Напоминаю: чай."), (7, kn.LATER_SOURCE, "включи музыку")]
