"""Ход продолжения просьбы после маршрута с поручениями (rob_box_project#6270, ``turn.continue_request``).

Стенд HIL 19.12.2026 06:02Z и 11:03Z, проба A: «Сейчас в холл войдут двое гостей - встреть их и проведи по этажу:
столовая, аудитория 101, потом обратно в холл». Модель оба раза клала в команду только встречу (поездка в холл,
разворот к людям, подъезд с поручением «поздоровайся, позови за собой»): вести можно, когда гости пришли. Встреча
прошла, а экскурсия не начиналась: поручение по приезде ехать не может, а хода после вереницы у просьб людей не было
(у задания оператора он есть). Теперь вереница по реплике человека с поручениями, что прошла вся, даёт модели один ход
с пометкой ``knowledge.REQUEST_NOTE``: остаток просьбы - одной командой, сделано всё - ``passed``.

LLM нет: ответы модели - заготовки по порядку вызовов, владельцы - заглушки (``stop_stand``).
"""

import asyncio
from dataclasses import replace

import pytest

from rob_box_dialog import address, phrases
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import PERFORM_ANSWER, VOICE, Addressed
from rob_box_dialog.command import parse
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.turn import Answer, _Turn, progress_due, settle
from stop_stand import TRIP, Checked, Ports, continues_request, engine_for, trip, words  # noqa: E402 — стенд рядом

HEARD = ("Робот, съезди в холл, встреть двух гостей и проведи их по этажу: столовая, аудитория 101, потом обратно "
         "в холл")
MEET = "Поздоровайся с гостями, представься гидом, позови за собой."
TELL = "Повернись к гостям, посчитай их, расскажи об этом месте."
BYE = "Повернись к гостям, попрощайся."
HELLO = "Здравствуйте! Я Роббокс, ваш гид. Идите за мной."
GOODBYE = "Экскурсия окончена, до свидания!"
NO_VERB = "Роббокс, из санузла сигаретами тянет — разберись и доложи Петру Сергеевичу"
LOOK_AROUND = "Глянь, курит ли там кто. Если курит - скажи, что здесь не курят."


@pytest.fixture(autouse=True)
def _short_reply_windows(monkeypatch):
    """После слов хода остановки вереница ждёт ответа человека; здесь никто не отвечает - окно в один шаг опроса."""
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)


def route(*steps):
    return Answer(parse({"actions": list(steps)}), "stub")


def run_turns(ports, *turns):
    """Ходы по порядку ``(текст, источник)``; после каждого - вереницы до конца (с ходом продолжения и его вереницей)."""

    async def main():
        engine = engine_for(ports)
        for text, source in turns:
            await engine.run(Addressed(text, source))
            await settle(engine)
            await asyncio.sleep(0)
        return engine

    return asyncio.run(main())


def went(ports):
    return [row[1] for row in ports.log if row[0] == "go"]


def said(ports):
    return [row[1] for row in ports.log if row[0] == "say"]


def notes(ports):
    """Пометки ходов продолжения просьбы - реплики модели в этих ходах."""
    return [messages[-1]["content"].splitlines()[-1] for messages, _tools in ports.asked if continues_request(messages)]


# -- встреча прошла - экскурсия планируется ходом продолжения ----------------------------------------------------------


def test_after_the_meeting_the_request_goes_on_and_the_tour_is_planned():
    """Проба A: в команде только встреча. После неё модель получает ход с пометкой и словами просьбы - и кладёт
    экскурсию одной командой; её поездки едут без вопроса (глагол просьбы), после экскурсии продолжения нет."""
    ports = Ports([
        route(trip("холл", MEET)),
        words(HELLO),
        route(trip("столовая", TELL), trip("аудитория 101", TELL), trip("холл", BYE)),
        words("Это столовая."),
        words("Это аудитория 101."),
        words(GOODBYE),
    ])
    run_turns(ports, (HEARD, VOICE))
    assert went(ports) == ["холл", "столовая", "аудитория 101", "холл"]
    assert notes(ports) == [kn.REQUEST_NOTE.format(summary=kn.TASK_NOTE_DONE, request=HEARD, left="")], \
        "продолжение одно: вереница самого продолжения своего не даёт"
    assert said(ports)[-1] == GOODBYE and not ports.answers


def test_after_the_whole_tour_the_continuation_passes_silently():
    """Экскурсия целиком в одной команде (проба B): ход продолжения есть, модель отвечает ``passed`` - ни слова после
    прощания."""
    ports = Ports([
        route(trip("холл", MEET), trip("столовая", TELL), trip("холл", BYE)),
        words(HELLO),
        words("Это столовая."),
        words(GOODBYE),
    ])
    run_turns(ports, (HEARD, VOICE))
    assert went(ports) == ["холл", "столовая", "холл"]
    assert len(notes(ports)) == 1 and ports.log[-1][0] == "ask", "последнее - вопрос продолжения, ответ - passed"
    assert said(ports)[-1] == GOODBYE


def test_the_continuation_may_pass_when_the_request_asked_to_tell():
    """Стенд HIL 19.12.2026 13:53:44Z (ядро 0.7.178): в словах просьбы «коротко расскажи о месте» - форма хода
    продолжения требовала речи, ``passed`` модели мост отбил ``speech_asked`` трижды, и после прощания в холле
    прозвучало «Рассказать не вышло. Скажи ещё раз?». «Расскажи» просьбы сказано на остановках."""
    heard = f"{HEARD}. На каждой точке коротко расскажи о месте."
    ports = Checked([
        route(trip("холл", MEET), trip("столовая", TELL), trip("холл", BYE)),
        words(HELLO),
        words("Это столовая."),
        words(GOODBYE),
    ])
    run_turns(ports, (heard, VOICE))
    assert len(notes(ports)) == 1 and ports.judged[-1] == [], "passed хода продолжения валиден"
    assert said(ports)[-1] == GOODBYE


@pytest.mark.parametrize("heard, refused", [
    ("Робот, объедь столовую и аудиторию сто один, в каждой спроси у людей, как дела", True),
    ("Робот, объедь столовую и аудиторию сто один, спроси у людей, как дела, и вернись", False),
    ("Робот, съезди в столовую, спроси у людей, как дела, и проведи их по этажу", False),
])
def test_the_continuation_goes_only_where_the_request_named_the_places(heard, refused):
    """Сухой стенд 27.12.2026: объехал оба места, спросил - и сам поехал в холл «отчитаться». Места просьба перечислила
    сама - продолжение едет только в них; зовут и дальше («вернись», «по этажу») - едет."""
    ports = Checked([route(trip("столовая", TELL), trip("аудитория 101", TELL)), words("Как дела?"), words("Как дела?"),
                     route(trip("холл", BYE)), words(GOODBYE)])
    ports.waypoints = lambda: ("столовая", "аудитория 101", "холл")
    run_turns(ports, (heard, VOICE))
    assert ports.judged[3] == ([kn.VIOLATION_UNASKED_PLACE] if refused else [])
    assert ("холл" in went(ports)) is not refused


# -- продолжения нет -------------------------------------------------------------------------------------------------


def test_a_route_without_errands_gives_no_continuation():
    """Голые поездки - всё, о чём просили: модель после них не зовут."""
    ports = Ports([route(trip("кухня"), trip("холл"))])
    run_turns(ports, ("Робот, съезди на кухню, потом в холл", VOICE))
    assert went(ports) == ["кухня", "холл"] and len(ports.asked) == 1


@pytest.mark.parametrize("heard, first, asked, then", [
    ("Робот, поезжай в холл, встреть гостей и проводи их в столовую", "холл", 2, ["холл", "столовая"]),  # только встреча
    ("Робот, съезди в холл", "холл", 1, ["холл"]), ("Робот, съезди на склад", "холл", 1, ["холл"]),  # место одно
])
def test_a_place_left_out_of_the_route_goes_on(heard, first, asked, then):
    """Сухой стенд 27.12.2026: «встреть гостей в холле и проводи их в столовую» - 2 команды из 24 с одной поездкой в холл,
    без поручения: просьба на этом кончалась."""
    ports = Ports([route(trip(first)), route(trip("столовая"))])
    ports.waypoints = lambda: ("столовая", "аудитория 101", "холл")
    run_turns(ports, (heard, VOICE))
    assert went(ports) == then and len(ports.asked) == asked
    assert all(kn.GOAL_MORE_FRESH.format(places="столовая") in note for note in notes(ports))


def test_a_tour_of_the_floor_that_ended_with_the_meeting_goes_on():
    """«Встреть гостей и проведи по этажу», а в команде одна поездка без поручения (сухой стенд 27.12.2026: 1 раз из 5): дальше -
    остальные точки карты; маршрут по местам был - не добавляем."""
    heard = "Робот, встреть гостей в холле и проведи по этажу"
    ports = Ports([route(trip("холл")), route(trip("столовая"), trip("кухня"))])
    ports.waypoints = lambda: ("столовая", "кухня", "холл")
    run_turns(ports, (heard, VOICE))
    assert went(ports) == ["холл", "столовая", "кухня"]
    assert kn.GOAL_MORE_FRESH.format(places="столовая, кухня") in notes(ports)[0]
    ports = Ports([route(trip("холл"), trip("столовая"))])
    ports.waypoints = lambda: ("столовая", "кухня", "холл")
    run_turns(ports, (heard, VOICE))
    assert went(ports) == ["холл", "столовая"] and len(ports.asked) == 1


def test_a_turn_to_people_that_did_not_work_out_does_not_end_the_request():
    """Доехал, а повернуться к людям не вышло (тесно) - просьба на этом не кончается."""
    ports = Ports([route(trip("холл"), {"tool": kn.FACE_GROUP_TOOL, "args": {}}), route(trip("столовая"))],
                  outcome={kn.FACE_GROUP_TOOL: ("rejected", "blocked")})
    ports.waypoints = lambda: ("столовая", "холл")
    run_turns(ports, ("Робот, поезжай в холл, встреть гостей и проводи их в столовую", VOICE))
    assert went(ports) == ["холл", kn.FACE_GROUP_TOOL, "столовая"]


def test_a_failed_route_gives_no_continuation():
    """Не доехал - итог сказал почему; повторять провал продолжению незачем."""
    ports = Ports([route(trip("холл", MEET), trip("столовая", TELL))], outcome={"холл": ("rejected", "aborted")})
    run_turns(ports, (HEARD, VOICE))
    assert went(ports) == ["холл"] and notes(ports) == [] and len(ports.asked) == 1


# -- «да» на предложение поехать: продолжение видит просьбу, а не «да» -------------------------------------------------


def test_after_yes_to_an_offered_trip_the_continuation_sees_the_request():
    offered = replace(parse({"actions": [trip("санузел", LOOK_AROUND)]}), unasked=(TRIP,))
    ports = Ports([Answer(offered, "stub"), words("Здесь не курят, потушите, пожалуйста.")])
    run_turns(ports, (NO_VERB, VOICE), ("да", PERFORM_ANSWER))
    assert went(ports) == ["санузел"]
    assert notes(ports) == [kn.REQUEST_NOTE.format(summary=kn.TASK_NOTE_DONE, left="",
                                                   request=f"{NO_VERB}{kn.REQUEST_WORDS_JOIN}да")]


def test_the_request_sources_are_replies_of_a_person():
    assert set(kn.REQUEST_FROM_SOURCES) == {address.VOICE, address.ASK_REPLY, address.PERFORM_ANSWER,
                                            address.GREETING_REPLY, address.ALONE_PHRASE, address.BACKLOG_PICKUP,
                                            kn.LATER_SOURCE, kn.REQUEST_SOURCE}


# -- фразы ожидания --------------------------------------------------------------------------------------------------


def test_the_continuation_waits_for_the_model_silently():
    """«Секунду, думаю.» после прощания, а следом ``passed`` - пустые слова: ход продолжения ждёт модель молча. Его
    поездка - как у всех: «Еду, секунду.»."""
    engine = engine_for(Ports([]))
    turn = _Turn("t9", 0, kn.REQUEST_NOTE, kn.REQUEST_SOURCE, TurnDeadline())
    assert progress_due(engine, turn) is None
    turn.waiting, turn.waiting_tool = "action.motion", TRIP
    assert progress_due(engine, turn) in phrases.catalog()[kn.PROGRESS_PHRASES["action.motion"]]


def test_turning_to_the_group_has_its_own_waiting_phrase():
    """Стенд HIL 19.12.2026 11:09:35Z: разворот к гостям 7 с - «Еду, секунду.» класса движения; теперь своя фраза."""
    engine = engine_for(Ports([]))
    turn = _Turn("t9", 0, "Робот, повернись к нам", VOICE, TurnDeadline())
    turn.waiting = kn.call_class(kn.FACE_GROUP_TOOL, {})
    turn.waiting_tool = kn.FACE_GROUP_TOOL
    assert progress_due(engine, turn) in phrases.catalog()["face_group.progress"]


# -- правила промпта -------------------------------------------------------------------------------------------------


def test_the_route_rule_tells_about_the_continuation_turn():
    [route_rule] = [rule for rule in kn.PROMPT_RULES if rule.key == "route"]
    head = kn.REQUEST_NOTE.split(":")[0]
    assert f"«{head}: …]»" in route_rule.text and "`passed`" in route_rule.text
    [tour] = [rule for rule in kn.PROMPT_RULES if rule.key == "tour"]
    assert "Nothing is planned after this command" not in tour.text, "после команды теперь есть ход продолжения"
