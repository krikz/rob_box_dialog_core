"""«Когда увидишь Денчика, говори с ним на китайском» - манера на весь разговор и каждую встречу, пока не отменят (ADR-0182).

Робот 28.12.2026: узнал Денчика, поздоровался по-китайски, а дальше говорил по-русски - дело кончилось на первом ответе.
"""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later, later_manner
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.later_deed import listed, unlisted
from rob_box_dialog.later_wait import Seen
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.turn import settle
from stop_stand import Ports, engine_for, words  # noqa: E402 - стенд рядом

DENCHIK = SpeakerRef(person_ref="p7", name="Денчик", name_state="confirmed")
SHIFU = SpeakerRef(person_ref="p1", name="Шифу", name_state="confirmed")
HEARD = "когда увидишь денчика говори с ним на китайском языке"  # распознавание 28.12.2026, без запятых
NOTE = later_manner.NOTE.format(mode="на китайском")


@pytest.mark.parametrize("text, rule", [
    (HEARD, ("Денчика", "когда увидишь Денчика", "на китайском", False)),
    ("говори с Денчиком по-китайски", ("Денчиком", "при встрече с Денчиком", "на китайском", False)),
    ("каждый раз, когда встретишь Машу, общайся с ней на вы", ("Машу", "каждый раз, когда встретишь Машу", "на вы", False)),
    ("отвечай Петру стихами", ("Петру", "при встрече с Петру", "стихами", False)),
    ("хватит говорить с Денчиком на китайском", ("Денчиком", "при встрече с Денчиком", "на китайском", True)),
    ("больше не разговаривай с денчиком по-китайски", ("Денчиком", "при встрече с Денчиком", "на китайском", True)),
])
def test_a_manner_for_one_person_is_read_by_the_code(text, rule):
    assert later_manner.request(text) == later_manner.Rule(*rule)


@pytest.mark.parametrize("text", [
    "скажи Денчику привет по-китайски", "говори со мной на китайском", "говори с ним на китайском", "говори на китайском",
    "когда увидишь Денчика, передай ему, что ужин готов", "говори с Денчиком громче", "когда увидишь Денчика, говори с Машей на вы",
    "спой песню на китайском", "",
])
def test_other_requests_are_not_a_manner(text):
    assert later_manner.request(text) is None


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 28, 19, 40).timestamp()

    def __call__(self):
        return self.now


def booked(clock, heard=HEARD):
    book = later.Later("", clock, steady=clock, people=lambda: ("Денчик",))
    reply = book.call(later_manner.request(heard).arguments(), heard=heard)
    return book, reply


def test_the_manner_is_kept_until_cancelled_and_greets_once_a_visit():
    clock = Clock()
    book, reply = booked(clock)
    assert reply.said == "Когда увижу Денчика, буду отвечать на китайском. Помню, пока не отменишь."
    clock.now += 5
    first = book.met(Seen("Денчик", away=60))
    assert [(due.kind, due.text, due.say) for due in first] == [("remind", "", "你好！很高兴见到你！")], "здоровается код, не модель"
    clock.now += 30
    assert book.met(Seen("Денчик", away=60, here=30)) == (), "он ещё здесь"
    clock.now += 3600
    assert book.met(Seen("Денчик", away=3000)) == (), "отходил на час - не новая встреча"
    clock.now += 3 * 3600
    assert len(book.met(Seen("Денчик", away=3 * 3600))) == 1, "пропал на три часа - снова здоровается"
    clock.now += 400 * 86400
    book.tick()
    assert [(deed.meet, deed.manner, deed.done) for deed in book.items] == [("Денчика", "на китайском", 0.0)], "срока нет"


def test_cancel_and_replace_by_the_same_words():
    clock = Clock()
    book, _ = booked(clock)
    english = "говори с Денчиком на английском"
    assert book.call(later_manner.request(english).arguments(), heard=english).done
    assert [deed.manner for deed in book.items] == ["на английском"], "новая манера заменяет прежнюю"
    clock.now += 5
    assert [due.say for due in book.met(Seen("Денчик", away=60))] == ["Hello, Денчик! Nice to see you!"]
    stop = "хватит говорить с денчиком на английском"
    assert book.call(later_manner.request(stop).arguments(), heard=stop).said.startswith("Отменил")
    assert book.items == []


def test_the_model_may_cancel_it_by_its_words():
    book, _ = booked(Clock())
    assert book.call({"do": "cancel", "what": "говори на китайском"}, heard="хватит по-китайски").done
    assert book.items == []


def test_the_list_keeps_the_manner_through_a_restart():
    book, _ = booked(Clock())
    [deed] = unlisted(listed(book.items))
    assert (deed.manner, deed.each, deed.text) == ("на китайском", True, "говори на китайском")
    old = '[{"kind": "act", "text": "говори на китайском", "meet": "Денчика"}]'
    assert unlisted(old)[0].manner == "", "список старой версии читается"


class Plans:
    def __init__(self, book):
        self.book = book

    def planned(self):
        return later.planned(self.book.items, self.book._time)


@pytest.mark.parametrize("speaker, faces, source, noted", [
    (DENCHIK, (), VOICE, True),
    (SHIFU, ("Денчик",), VOICE, False),
    (None, ("Денчик",), VOICE, True),
    (None, ("денчик",), VOICE, True),  # FaceSightings.during - в нижнем регистре
    (SpeakerRef(person_ref="p9", name_state="unknown"), ("Денчик",), VOICE, True),
    (None, ("Денчик", "#12"), VOICE, False),
    (None, ("#12",), VOICE, False),
    (SpeakerRef(person_ref="p7", name="Денчик", name_state="contested"), ("Денчик",), VOICE, False),
    (DENCHIK, (), SOURCE_TELEGRAM, False),
])
def test_the_note_goes_only_to_him(speaker, faces, source, noted):
    ports = Plans(booked(Clock())[0])
    assert later_manner.note(ports, speaker, faces, source) == (NOTE if noted else "")


def test_two_manners_for_one_name_are_not_guessed():
    plans = [SimpleNamespace(manner="на китайском", meet="Денчика", done=False), SimpleNamespace(manner="на вы", meet="Дениса", done=False)]
    assert later_manner.matching(plans, "Денис") == ""


class Book(Ports):
    """Ход с настоящим списком дел: тул ``later`` отвечает, как у робота, со словами человека."""

    def __init__(self, answers):
        super().__init__(answers)
        self.clock = Clock()
        self.book = later.Later("", self.clock, steady=self.clock, people=lambda: ("Денчик",))
        self.heard = ""

    def planned(self):
        return later.planned(self.book.items, self.book._time)

    async def execute(self, actions, snapshot, turn_id):
        calls = [call for call in actions if call.tool == kn.LATER_TOOL]
        if not calls:
            return await super().execute(actions, snapshot, turn_id)
        out = []
        for n, call in enumerate(calls):
            reply = self.book.call(call.args, heard=self.heard)
            self.log.append(("later", call.args["do"]))
            out.append(self.result(call, snapshot, f"{turn_id}/{n}", "done" if reply.done else "rejected", reply.reason or None, reply.data()))
        return out

    @staticmethod
    def result(call, snapshot, ref, status, reason, data):
        from rob_box_dialog.respond import ActionResult

        return ActionResult(ref, snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool], status, reason, data)


def talk(ports, *turns):
    session = Session("personality")

    async def main():
        engine = engine_for(ports, session)
        for speaker, addressed in turns:
            session.set_speaker(speaker)
            ports.heard = addressed.text
            await engine.run(addressed)
            await settle(engine)

    asyncio.run(main())


def asked_last(ports):
    return ports.asked[-1][0][-1]["content"]


def test_the_whole_talk_keeps_the_manner():
    """Шифу просит, Денчик говорит - пометка к каждой его реплике; Шифу - без неё; отменили - пометки больше нет."""
    ports = Book([words("你好，我很好！"), words("Всё хорошо."), words("Хорошо.")])
    talk(ports, (SHIFU, Addressed("говори с Денчиком на китайском", VOICE)))
    assert ports.asked == [] and ("later", "act") in ports.log, "просьбу ставит код, модель не зовётся"
    assert ("say", "При встрече с Денчиком, буду отвечать на китайском. Помню, пока не отменишь.") in ports.log
    talk(ports, (DENCHIK, Addressed("как дела?", VOICE)))
    assert asked_last(ports).endswith(NOTE)
    talk(ports, (SHIFU, Addressed("как дела?", VOICE)))
    assert NOTE not in asked_last(ports)
    talk(ports, (SHIFU, Addressed("хватит говорить с Денчиком на китайском", VOICE)))
    assert ("later", "cancel") in ports.log and ports.book.items == []
    talk(ports, (DENCHIK, Addressed("а теперь?", VOICE)))
    assert NOTE not in asked_last(ports)


def test_an_unknown_voice_with_his_face_alone_gets_the_note():
    ports = Book([words("你好！")])
    ports.book.call(later_manner.request(HEARD).arguments(), heard=HEARD)
    talk(ports, (None, Addressed("привет", VOICE, phrase_faces=("Денчик",))))
    assert asked_last(ports).endswith(NOTE)
