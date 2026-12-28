"""«Скажи Маше, что ужин готов», а Маши рядом нет: передать при встрече, а не говорить в пустоту (ADR-0182).

Кто рядом, код знает по лицам в кадре за время самой фразы (``Addressed.phrase_faces``). Её нет, а все лица в кадре знакомые - дело до
встречи, как «передай Маше…». Лиц нет, есть незнакомое (может, это она) или она в кадре - решает модель, как раньше.
"""

import asyncio
from datetime import datetime

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.later_pass import told_away
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import settle
from stop_stand import Ports, engine_for, words  # noqa: E402 - стенд рядом

MASHA = {"do": "remind", "when": "когда увидишь Машу", "what": "ужин готов"}


@pytest.mark.parametrize("text, faces, args", [
    ("скажи Маше, что ужин готов", ("шифу",), MASHA),
    ("скажи маше что ужин готов", ("шифу",), MASHA),  # так слышит распознавание
    ("скажи Маше привет", ("шифу",), {"do": "remind", "when": "когда увидишь Машу", "what": "привет"}),
    ("скажите Марии Ивановне, что занятие перенесли", ("шифу",),
     {"do": "remind", "when": "когда увидишь Марию Ивановну", "what": "занятие перенесли"}),
    ("скажи Маше, что ужин готов", ("маша", "шифу"), {}),
    ("скажи Маше, что ужин готов", ("мария",), {}),
    ("скажи Маше, что ужин готов", (), {}),
    ("скажи Маше, что ужин готов", ("шифу", "#12"), {}),
    ("скажи мне, что ты видишь", ("шифу",), {}),
    ("скажи, что ты видишь", ("шифу",), {}),
    ("скажи анекдот", ("шифу",), {}),
    ("скажи Маше, что ужин готов, и включи музыку", ("шифу",), {}),
])
def test_tell_her_while_she_is_away(text, faces, args):
    assert told_away(text, faces) == args


class Book(Ports):
    """Ход с настоящим списком дел: тул ``later`` отвечает, как у робота."""

    def __init__(self, answers):
        super().__init__(answers)
        clock = lambda: datetime(2026, 12, 28, 20, 0).timestamp()  # noqa: E731
        self.book = later.Later("", clock, steady=clock, people=lambda: ("Маша",))

    def planned(self):
        return later.planned(self.book.items, self.book._time)

    async def execute(self, actions, snapshot, turn_id):
        if not all(call.tool == kn.LATER_TOOL for call in actions):
            return await super().execute(actions, snapshot, turn_id)
        out = []
        for n, call in enumerate(actions):
            reply = self.book.call(call.args)
            self.log.append(("later", call.args["do"]))
            out.append(ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                                    "done" if reply.done else "rejected", reply.reason or None, reply.data()))
        return out


def talk(ports, addressed):
    async def main():
        engine = engine_for(ports, Session("personality"))
        await engine.run(addressed)
        await settle(engine)

    asyncio.run(main())


def test_she_is_away_and_the_code_puts_it_off():
    ports = Book([])
    talk(ports, Addressed("скажи Маше, что ужин готов", VOICE, phrase_faces=("шифу",)))
    assert ports.asked == [] and ("later", "remind") in ports.log
    assert ("say", "Когда увижу Машу, передам: ужин готов.") in ports.log


@pytest.mark.parametrize("addressed", [
    Addressed("скажи Маше, что ужин готов", VOICE, phrase_faces=("маша", "шифу")),
    Addressed("скажи Маше, что ужин готов", VOICE),
    Addressed("скажи Маше, что ужин готов", SOURCE_TELEGRAM),
])
def test_she_may_be_here_and_the_model_answers(addressed):
    ports = Book([words("Маша, ужин готов!")])
    talk(ports, addressed)
    assert len(ports.asked) == 1 and ports.book.items == []
