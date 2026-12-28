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


# -- до встречи: «когда придёт Маша, передай ей…» --------------------------------------------------------------------

DINNER = Due("remind", "ужин в холодильнике", "Маша, просили передать: ужин в холодильнике.", met="Маша")
KEYS = Due("act", "спроси, где ключи", asked_at="в 15:20", met="Степаныч")


def test_the_one_who_came_is_told_once():
    """Повтор через полминуты услышала бы пустая комната."""
    assert [text for _, _, text in Host().go(DINNER)] == [DINNER.say]


@pytest.mark.parametrize("due", [DINNER, KEYS])
def test_the_one_who_came_does_not_wait_for_the_trip_and_the_greeting(due):
    """Робот объезжает этаж и встретил Степаныча; поздоровался и ждёт «привет» - человек пройдёт мимо."""
    host = Host(arrives_at=300.0, frame="GreetingReply")
    assert [at for at, _, _ in host.go(due)] == [0.0]


def test_the_one_who_came_waits_for_the_end_of_the_speech():
    assert Host(free_at=7.0).go(DINNER)[0][0] == 7.0 and Host(free_at=7.0).go(KEYS)[0][0] == 7.0


def test_a_trip_at_the_meeting_waits_for_the_other_trip():
    assert Host(arrives_at=50.0).go(Due("act", "поезжай в столовую", met="Маша"))[0][0] == 50.0


@pytest.mark.parametrize("met, here", [("Маша", "Маша здесь."), ("*", "Здесь кто-то есть.")])
def test_the_chat_is_told_who_came(met, here):
    """«Когда придёт Маша, включи музыку» из чата: без этого там - одно «Включаю музыку» ни с того ни с сего."""
    due = Due("act", "включи музыку", chat="telegram:7", asked_at="в 15:20", met=met)
    assert Host().go(due) == [(7, kn.LATER_SAY_SOURCE, here), (7, kn.LATER_SOURCE, "включи музыку")]
    assert Host().go(due._replace(met="")) == [(7, kn.LATER_SOURCE, "включи музыку")]


@pytest.mark.parametrize("text, waits", [
    ("пришли мне фото с камеры", False), ("сфотографируй того, кто пришёл, и пришли снимок в чат", False),
    ("пришли фото и включи музыку", True), ("съезди в столовую и пришли фото", True), ("пришли фото и расскажи сказку", True),
])
@pytest.mark.parametrize("met", ["", "*"])
def test_a_photo_to_the_chat_waits_for_nothing(text, waits, met):
    """Робот поёт или едет, а человек у камеры ждать не станет; снимок никому не мешает."""
    host = Host(free_at=100.0, arrives_at=100.0)
    host.go(Due("act", text, chat="telegram:7", asked_at="в 15:20", met=met))
    assert host.turns[-1] == (7, kn.LATER_SOURCE, text) and host.now == (100.0 if waits else 0.0)


CAT = Due("act", "полай", asked_at="в 15:20", met="*cat", here="Вижу кота.")
PLUG = Due("act", "полай", asked_at="в 15:20", met="*unplugged", here="Провод отключили.")


@pytest.mark.parametrize("due, at", [(CAT, 0.0), (CAT._replace(text="поезжай в столовую"), 300.0), (PLUG, 300.0)])
def test_the_cat_goes_away_and_the_plug_does_not(due, at):
    """Кошка ждать не станет: робот лает и на ходу. А о проводе и песне он помнит, пока едет."""
    assert Host(arrives_at=300.0).go(due) == [(at, kn.LATER_SOURCE, due.text)]


def test_the_chat_is_told_about_the_cat():
    host = Host(free_at=100.0)
    assert host.go(CAT._replace(text="пришли фото", chat="telegram:7")) == [
        (7, kn.LATER_SAY_SOURCE, "Вижу кота."), (7, kn.LATER_SOURCE, "пришли фото")] and host.now == 0.0


@pytest.mark.parametrize("due, at", [
    (Due("remind", "", "Вижу кота. Сообщаю, как просили.", met="*cat"), [0.0]),
    (Due("remind", "взять ключи", "Провод отключили. Напоминаю: взять ключи.", met="*unplugged"), [0.0, AGAIN_S]),
    (Due("remind", "", "Освободился. Сообщаю, как просили.", met="*free"), [300.0, 300.0 + AGAIN_S]),
])
def test_what_is_said_at_the_event(due, at):
    """«Скажи, когда освободишься» - доехал и сказал; напоминание о ключах, как всякое, звучит ещё раз, если никто не отозвался."""
    assert [when for when, _, _ in Host(arrives_at=300.0).go(due)] == at


def test_a_photo_aloud_waits_like_everything():
    """Без чата снимок слать некуда: просьбу решает Личность в свою очередь."""
    assert Host(free_at=20.0).go(Due("act", "пришли фото", asked_at="19:40"))[0][0] == 20.0


@pytest.mark.parametrize("host, ready", [
    (Host(), True), (Host(free_at=5.0), False), (Host(frame="Silence"), False), (Host(frame="OperatorHold"), False),
    (Host(frame=kn.ASK_REPLY_SCENE), False), (Host(frame="GreetingReply"), True), (Host(arrives_at=99.0), True),
])
def test_when_the_robot_may_speak_to_the_one_who_came(host, ready):
    host.now = 1.0
    assert host.later.ready() is ready


def test_the_one_who_has_just_spoken_is_answered_first():
    host = Host()
    host.now = 10.0
    host.later.heard()
    assert not host.later.ready()
    host.now += later_turns.TALK_S
    assert host.later.ready()


class Asked(Host):
    """Робот спросил того, кто пришёл: после хода открыто окно ответа."""

    async def turn(self, addressed):
        await super().turn(addressed)
        self.frame = kn.ASK_REPLY_SCENE

    def go(self, due, *answers):
        """Ответы - пока робот ждёт; возвращает дела, на которые ответили."""
        async def main():
            work = asyncio.ensure_future(self.later.work(due))
            while self.later._question is None:
                await asyncio.sleep(0)
            told = [self.later.answered(text, ()) for text in answers]
            await work
            return told

        return asyncio.run(main())


def test_the_answer_belongs_to_the_question():
    host = Asked()
    assert host.go(KEYS, "ключи у вахтёра", "и ещё одни у Маши") == [KEYS, None], "ответ - один"


def test_a_question_in_return_is_not_the_answer_yet():
    assert Asked().go(KEYS, "а какие ключи?", "у вахтёра") == [None, KEYS]


def test_another_talk_is_not_the_answer():
    host = Asked()
    host.go(KEYS)
    host.later.heard(reply=True)
    host.later.heard()
    assert host.later.answered("у вахтёра", ()) is None


def test_the_silence_is_told_to_the_chat():
    host = Asked()
    host.go(KEYS._replace(report="telegram:7"))
    assert host.turns[-1] == (7, kn.LATER_SAY_SOURCE, "Степаныч здесь. Я спросил, но ответа не расслышал.")
    answered = Asked()
    answered.go(KEYS._replace(report="telegram:7"), "у вахтёра")
    assert len(answered.turns) == 1, "ответ в чат шлёт владелец списка"


def test_what_was_asked_in_the_chat_comes_to_the_chat():
    host = Host()
    said = host.go(Due("remind", "чай", "Напоминаю: чай.", "telegram:7"), Due("act", "включи музыку", "", "telegram:7", "19:40"))
    assert said == [(7, kn.LATER_SAY_SOURCE, "Напоминаю: чай."), (7, kn.LATER_SOURCE, "включи музыку")]
