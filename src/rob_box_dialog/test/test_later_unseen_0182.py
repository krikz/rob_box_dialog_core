"""Чего робот не дождётся, а просят (``later_unseen``, ADR-0182): «когда чайник закипит, скажи» - честный отказ, а не «слежу за ним»."""

from datetime import timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later, later_plans, later_unseen, tools_view
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import parse
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer
from stop_stand import words  # noqa: E402 — стенд рядом
from test_later_turn_0182 import Planner, put, run, said

KETTLE = "когда чайник закипит, скажи"
REFUSED = "Такого я не замечу. Жду времени, человека, кошку или собаку, условного слова. Скажи иначе — запомню."


@pytest.mark.parametrize(
    "text, condition",
    [
        (KETTLE, "когда чайник закипит"),
        ("скажи, когда чайник закипит", "когда чайник закипит"),
        ("как чайник закипит, скажи", "как чайник закипит"),
        ("крикни, как суп сварится", "как суп сварится"),
        ("как только закипит чайник, позови меня", "как только закипит чайник"),
        ("когда чайник закипит скажи мне", "когда чайник закипит"),
        ("предупреди, если пойдёт дождь", "если пойдёт дождь"),
        ("когда суп будет готов, позови", "когда суп будет готов"),
        ("дай знать, когда приедет такси", "когда приедет такси"),
        ("напиши мне, если погаснет свет", "если погаснет свет"),
        ("если почувствуешь запах газа, скажи", "если почувствуешь запах газа"),
        ("когда услышишь шум, позови меня", "когда услышишь шум"),
        ("если я упаду, позови Машу", "если я упаду"),
        ("если Маша не придёт к ужину, напиши мне", "если Маша не придёт к ужину"),
        ("когда посылка придёт, напиши мне", "когда посылка придёт"),
        ("как мультик закончится, скажи мне", "как мультик закончится"),
    ],
)
def test_what_the_robot_will_not_notice(text, condition):
    assert later_unseen.asked(text).said == condition
    reply = later.Later(zone=timezone.utc).call({"do": "remind", "when": condition, "what": "сказать"}, heard=text)
    assert (reply.done, reply.reason, reply.said) == (False, "later_event", REFUSED)


@pytest.mark.parametrize(
    "text",
    [
        # замечает: человека, звук, конец песни, время, слово - и о заряде отказ свой
        "если кто-то войдёт, скажи",
        "когда залает собака, скажи",
        "когда закончится песня, скажи",
        "когда зарядишься, скажи",
        "через пять минут, когда чайник закипит, скажи",
        "когда я скажу вечеринка, включи музыку",
        # вопросы
        "скажи, когда будет Новый год",
        "скажи, когда приедет автобус",
        "скажи, когда родился Пушкин",
        "скажи, как пройдёт встреча",
        "скажи, что будет, если Земля остановится",
        "если ребёнок проглотит батарейку, что делать, скажи",
        "если дождь пойдёт, зонт взять?",
        "объясни, почему вода кипит, когда чайник нагревается",
        # вежливость, уговор о разговоре и сам робот
        "если хочешь, скажи что-нибудь",
        "если получится, скажи тост",
        "если понадобится помощь, скажи",
        "если Маша спросит, скажи, что я ушёл",
        "если у тебя что-то сломается, скажи",
        "когда поедешь на кухню, скажи",
        "если что-то пойдёт не так, скажи",
        # рассказ
        "напиши рассказ о том, что будет, если роботы захватят мир",
        "если завтра пойдёт снег, напиши стихотворение",
        "расскажи сказку, как лиса зайца перехитрит",
    ],
)
def test_what_is_not_such_a_request(text):
    assert later_unseen.asked(text) is None


@pytest.mark.parametrize(
    "text, seen",
    [(KETTLE, True), ("предупреди, если пойдёт дождь", True), ("съезди на кухню, и если там горит свет, скажи", False)],
)
def test_the_request_opens_the_tool(text, seen):
    """Без тула модель обещала: «Слежу за ним» (живая модель, 01.01.2027)."""
    names = [tool.name for tool in tools_view.available_tools(Session("personality", owners=OWNERS).snapshot, text=text)]
    assert (kn.LATER_TOOL in names) is seen


@pytest.mark.parametrize(
    "hears, sees, more",
    [
        (False, True, ", поднятой руки"),
        (True, False, " и звуков: лая, стука, звонка, писка"),
        (True, True, ", поднятой руки и звуков: лая, стука, звонка, писка"),
    ],
)
def test_the_refusal_names_only_what_the_robot_senses(hears, sees, more):
    book = later.Later(zone=timezone.utc, hears=lambda: hears, sees=lambda: sees)
    reply = book.call({"do": "remind", "when": "когда чайник закипит", "what": "сказать"}, heard=KETTLE)
    assert reply.said == REFUSED.replace("условного слова", f"условного слова{more}")


@pytest.mark.parametrize(
    "speech, reason",
    [
        ("Слежу за ним!", kn.VIOLATION_LATER_FORGOTTEN),
        ("Хорошо, крикну.", kn.VIOLATION_LATER_FORGOTTEN),
        ("Ничего не нашёл. Как только закипит, сообщу.", kn.VIOLATION_LATER_FORGOTTEN),
        ("Чайника я не услышу. Скажи, на сколько поставить таймер.", ""),
        ("Через сколько минут он закипит? Скажу.", ""),
        ("Чайник закипает минуты за три.", ""),
    ],
)
def test_a_promise_it_cannot_keep_is_returned_to_the_model(speech, reason):
    assert later_plans.owed(KETTLE, parse({"speech": speech, "actions": []})) == reason


@pytest.mark.parametrize(
    "args",
    [
        {"do": "act", "when": "когда закипит чайник", "promise": "скажу, когда закипит чайник"},  # так ответила живая модель
        {"do": "remind", "when": "когда закипит чайник"},
    ],
)
def test_the_kettle_without_a_deed_is_still_a_kettle(args):
    assert later.Later(zone=timezone.utc).call(args, heard=KETTLE).said == REFUSED


def test_what_to_do_is_taken_from_the_promise():
    args = {"do": "act", "when": "когда залает собака", "promise": "полаю в ответ"}
    reply = later.Later(zone=timezone.utc, hears=lambda: True).call(args, heard="когда залает собака, полай в ответ")
    assert reply.said == "Когда залает собака, полаю в ответ."


@pytest.mark.parametrize(
    "speech, kept",
    [
        ("Хорошо, я слежу за кастрюлей — как только суп сварится, скажу.", None),
        ("Хорошо, если кто-то постучит — сразу сообщу тебе.", None),
        ("Договорились! Колобок повесился.", "Колобок повесился."),
        ("Хорошо, слушай анекдот: приходит Вовочка в школу.", "Хорошо, слушай анекдот: приходит Вовочка в школу."),
        ("Этого я не замечу, увы.", "Этого я не замечу, увы."),
    ],
)
def test_next_to_the_tool_the_model_does_not_promise(speech, kept):
    """В чате слова модели шли следом за ответом тула (живая модель, 01.01.2027)."""
    results = [ActionResult("t1", 0, "telegram", kn.LATER_TOOL, "action", "rejected", "later_event")]
    assert later_plans.beside_tool(speech, results) == kept
    assert later_plans.beside_tool(speech, []) == speech


@pytest.mark.parametrize(
    "text, when",
    [
        ("как залает собака, напиши мне", "когда залает собака"),  # модель и со второго раза лаяла сама
        ("скажи, если кто войдёт", "если кто войдёт"),
        ("когда увидишь кошку, пришли фото", ""),
        ("напомни через час про врача", ""),
    ],
)
def test_only_to_tell_is_put_by_the_code(text, when):
    args = later_plans.by_code(kn.VIOLATION_LATER_FORGOTTEN, text)
    assert args == ({"do": "remind", "when": when, "what": "сказать"} if when else {})


def test_the_model_that_goes_to_look_keeps_its_word():
    going = parse({"speech": "Еду, скажу.", "actions": [{"tool": kn.TRIP_OFFER_TOOL, "args": {"waypoint": "кухня"}}]})
    assert later_plans.owed(KETTLE, going) == ""


def test_told_again_the_model_asks_the_tool():
    ports = Planner([words("Слежу за ним!"), Answer(parse({"speech": None, "actions": [put(do="remind", when="когда чайник закипит", what="сказать")]}), "stub")])
    run(ports, Addressed(KETTLE, VOICE))
    assert (said(ports), ports.book.items) == ([REFUSED], [])


def test_the_model_that_promises_twice_is_answered_by_the_code():
    ports = Planner([words("Слежу за ним!"), words("Хорошо, скажу.")])
    run(ports, Addressed(KETTLE, VOICE))
    assert (said(ports), ports.book.items) == ([REFUSED], [])
