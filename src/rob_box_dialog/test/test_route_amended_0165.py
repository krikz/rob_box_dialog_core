"""Маршрут правят на ходу: пропустить место, поменять порядок, а счёт цели идёт дальше (ADR-0165 §9.2).

Живая модель на сухом стенде 27.12.2026. «Аудиторию сто один пропусти, там закрыто» на остановке - «сто первую
пропускаю» - и поехал туда: тула поездки в ходе без имени робота нет. По имени робота модель присылала маршрут заново:
дорога начиналась сначала, цель «продай три газеты» теряла счёт («Продано 0 из 3.»), а в конце ход продолжения вёз
туда, что просили пропустить. Теперь место убирает код, а отвечает модель; остальные правки - новой командой.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import STOP_REPLY, VOICE, Addressed
from rob_box_dialog.command import HINTS, parse
from rob_box_dialog.route_words import says_it_skips, told_not_to_go, told_to_skip
from rob_box_dialog.turn import Answer, settle
from stop_stand import (TRIP, Checked, Road, continues_request, engine_for, trip, until,  # noqa: E402 — стенд рядом
                        words)

BRIEF = "Предложи газету тем, кто в кабинете."
PITCH = "Здравствуйте! Газету не желаете?"
PLAN = "Объеду кабинеты."
FINE = "Хорошо, туда не еду."
GOAL = {"kind": "sell", "target": 3, "item": "газета"}


class Events:
    """Писатель событий хода: копит события вереницы."""

    def __init__(self):
        self.chain = []

    def write(self, kind, *, turn_id, epoch, agent, text="", data=None):
        if kind == "chain":
            self.chain.append((text, dict(data or {})))

    def ends(self):
        return [data["statuses"] for _, data in self.chain if data["phase"] == "end"]


def route(*names, brief=None, goal=None, then=()):
    raw = {"speech": PLAN, "actions": [*(trip(name, brief) for name in names), *then]}
    return Answer(parse({**raw, kn.GOAL_FIELD: goal} if goal else raw), "stub")


def said(ports):
    return [text for kind, text in ports.log if kind == "say"]


def gone(ports):
    return [name for kind, name in ports.log if kind == "go"]


def last_line(asked):
    return asked[0][-1]["content"].splitlines()[-1]


def ahead(*places, here="", amend=""):
    here = kn.ROUTE_HERE_NOTE.format(place=here) if here else ""
    return " " + kn.ROUTE_AHEAD_NOTE.format(here=here, places=", ".join(places), amend=amend)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 5.0)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 5.0)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)


async def on_the_way(ports, events=None, order="Робот, объедь кабинеты"):
    engine = engine_for(ports, events=events)
    await engine.run(Addressed(order, VOICE))
    assert await until(lambda: ports.going is not None)
    return engine


async def at_the_stop(ports, engine=None):
    """До слов робота на остановке: окно ответа открыто."""
    engine = engine or await on_the_way(ports)
    ports.arrive()
    assert await until(lambda: engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None)
    return engine


def nobody_else(monkeypatch):
    """Дальше на остановках роботу не отвечают."""
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 0.0)


async def drive_on(ports, engine):
    """Доехать остаток: каждая поездка кончается приездом."""
    rest = asyncio.ensure_future(settle(engine))
    while not rest.done():
        if ports.going is not None and not ports.going.done():
            ports.arrive()
        await asyncio.sleep(0.005)
    await rest


# --- пропустить место -------------------------------------------------------------------------------------------------


def test_place_is_skipped_on_the_way_and_the_road_goes_on():
    """Поездка не начинается заново, модель только отвечает, пропущенное видно в ленте на своём месте."""
    async def main():
        ports, events = Road([route("кабинет 101", "кабинет 102", "холл"), words(FINE)]), Events()
        engine = await on_the_way(ports, events)
        await engine.run(Addressed("Робот, сто второй пропусти, там закрыто", VOICE))
        await drive_on(ports, engine)
        return ports, events

    ports, events = asyncio.run(main())
    assert gone(ports) == ["кабинет 101", "холл"]
    assert last_line(ports.asked[1]).endswith(
        "там закрыто" + kn.ROUTE_SKIPPED_NOTE.format(places="кабинет 102") + ahead("кабинет 101", "холл"))
    assert said(ports) == [PLAN, FINE, "Готово. Доехал: кабинет 101, холл."]
    assert events.ends() == [["done", kn.CHAIN_STEP_SKIPPED, "done"]]


@pytest.mark.parametrize("source, text", [
    (STOP_REPLY, "Сто второй кабинет пропусти, там закрыто"), (VOICE, "Робот, в сто второй не заезжай"),
    (VOICE, "Робот, в кабинет сто два не надо, там ремонт"),
])
def test_place_is_skipped_at_a_stop(monkeypatch, source, text):
    """Без имени робота - тоже: пропустить место можно так же, как остановить маршрут. Хода продолжения просьбы потом
    нет: он вёз бы туда, что просили пропустить."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF), words(PITCH), words(FINE), words(PITCH)])
        engine = await at_the_stop(ports)
        nobody_else(monkeypatch)
        await engine.run(Addressed(text, source))
        await drive_on(ports, engine)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101", "холл"] and said(ports) == [PLAN, PITCH, FINE, PITCH]
    assert last_line(ports.asked[2]).endswith(
        kn.ROUTE_SKIPPED_NOTE.format(places="кабинет 102") + ahead("холл", here="кабинет 101"))
    assert not [asked for asked in ports.asked if continues_request(asked[0])]


def test_last_place_is_skipped_and_the_route_ends_without_words_about_a_stop(monkeypatch):
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", brief=BRIEF), words(PITCH), words(FINE)])
        engine = await at_the_stop(ports)
        nobody_else(monkeypatch)
        await engine.run(Addressed("Сто второй пропусти, там закрыто", STOP_REPLY))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert gone(ports) == ["кабинет 101"] and said(ports) == [PLAN, PITCH, FINE]
    assert last_line(ports.asked[2]).endswith(kn.ROUTE_SKIPPED_NOTE.format(places="кабинет 102"))


def test_place_the_robot_is_driving_to_is_left_for_the_next_one():
    async def main():
        ports, events = Road([route("кабинет 101", "кабинет 102"), words(FINE)]), Events()
        engine = await on_the_way(ports, events)
        turn = asyncio.ensure_future(engine.run(Addressed("Робот, сто первый пропусти", VOICE)))
        assert await until(lambda: gone(ports)[-1] == "кабинет 102")
        await turn
        await drive_on(ports, engine)
        return ports, events

    ports, events = asyncio.run(main())
    assert [row for row in ports.log if row[0] in ("go", "halt")] == [
        ("go", "кабинет 101"), ("halt", ""), ("go", "кабинет 102")]
    assert said(ports) == [PLAN, FINE, "Готово. Доехал: кабинет 102."]
    assert events.ends() == [[kn.CHAIN_STEP_SKIPPED, "done"]]


def test_only_place_left_is_a_stop():
    """Ехать больше некуда - «в сто второй не надо ехать» гасит маршрут, как «не надо туда ехать»."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102")])
        engine = await on_the_way(ports)
        ports.arrive()
        assert await until(lambda: gone(ports)[-1] == "кабинет 102")
        await engine.run(Addressed("Робот, в сто второй не надо ехать", VOICE))
        await asyncio.wait_for(settle(engine), 2.0)
        return ports

    ports = asyncio.run(main())
    assert len(ports.asked) == 1
    assert said(ports) == [PLAN, "Остановился. Доехал: кабинет 101. Не доехал: кабинет 102."]


def test_place_the_robot_promised_to_skip_is_skipped(monkeypatch):
    """Слова человека код не разобрал, модель ответила без команды - обещание держит код: туда не едет, а дальше едет."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF), words(PITCH),
                      words("Понял, кабинет сто два пропускаю. Еду в холл!"), words(PITCH)])
        engine = await at_the_stop(ports)
        nobody_else(monkeypatch)
        await engine.run(Addressed("Там, где занятия, сейчас нельзя", STOP_REPLY))
        await drive_on(ports, engine)
        return ports

    assert gone(asyncio.run(main())) == ["кабинет 101", "холл"]


def test_what_the_robot_would_do_at_the_place_is_skipped_with_it():
    async def main():
        turn_left = {"tool": kn.MOVE_DIRECTION_TOOL, "args": {"direction": kn.TURN_DIRECTIONS[0]}}
        plan = Answer(parse({"speech": PLAN, "actions": [
            trip("кабинет 101"), trip("кабинет 102"), turn_left, trip("холл")]}), "stub")
        ports = Road([plan, words(FINE)])
        engine = await on_the_way(ports)
        await engine.run(Addressed("Робот, сто второй пропусти", VOICE))
        await drive_on(ports, engine)
        return ports

    assert gone(asyncio.run(main())) == ["кабинет 101", "холл"]


# --- остальные правки - новой командой -----------------------------------------------------------------------------


def reply_at_a_stop(monkeypatch, answer, text):
    """Слова без имени робота в первом кабинете, впереди - 102 и холл: нарушения ответа модели, тулы того хода и куда
    робот поехал потом."""
    class Judged(Checked, Road):
        pass

    async def main():
        plan = Answer(parse({"speech": PLAN, "actions": [
            trip("кабинет 101", BRIEF), trip("кабинет 102"), trip("холл")]}), "stub")
        ports = Judged([plan, words(PITCH), answer])
        engine = await at_the_stop(ports)
        nobody_else(monkeypatch)
        await engine.run(Addressed(text, STOP_REPLY))
        await drive_on(ports, engine)
        return ports

    ports = asyncio.run(main())
    return ports.judged[2], ports.asked[2][1], gone(ports)[1:]


def test_order_is_changed_at_a_stop_without_the_name_of_the_robot(monkeypatch):
    judged, tools, then = reply_at_a_stop(monkeypatch, route("холл", "кабинет 102"),
                                          "Давайте сначала в холл, а потом остальное")
    assert judged == [] and TRIP in tools and then == ["холл", "кабинет 102"]


def test_new_place_is_not_named_without_the_name_of_the_robot(monkeypatch):
    """Фраза без имени могла быть и не роботу: в место не из маршрута он поедет, когда его позовут."""
    judged, _, then = reply_at_a_stop(monkeypatch, route("склад"), "Поезжай лучше на склад, там чай пьют")
    assert judged == [kn.VIOLATION_OFF_ROUTE] and then == ["кабинет 102", "холл"]
    assert "по имени" in HINTS[kn.VIOLATION_OFF_ROUTE] and "по имени" in kn.ROUTE_AMEND_HERE_NOTE


def test_talk_at_a_stop_has_no_trips_in_the_tools(monkeypatch):
    _, tools, then = reply_at_a_stop(monkeypatch, words("Свежая, сегодняшняя."), "А газета свежая?")
    assert TRIP not in tools and kn.STOP_TOOL in tools and then == ["кабинет 102", "холл"]


# --- цель ------------------------------------------------------------------------------------------------------------


def sold(text, done):
    return Answer(parse({"speech": text, kn.GOAL_DONE_FIELD: done}), "stub")


def selling(monkeypatch, *answers, order, known=()):
    """Продать одну газету в первом кабинете, поправить маршрут словами ``order`` и доехать остаток."""
    async def main():
        ports = Road([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF, goal=GOAL), words(PITCH),
                      sold("Спасибо!", 1), *answers])
        ports.waypoints = lambda: tuple(known) or None
        engine = await at_the_stop(ports)
        await engine.run(Addressed("Давайте одну", STOP_REPLY))
        assert await until(lambda: engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None)
        nobody_else(monkeypatch)
        await engine.run(Addressed(order, VOICE))
        await drive_on(ports, engine)
        return ports

    return asyncio.run(main())


def test_new_order_of_the_places_keeps_the_count(monkeypatch):
    ports = selling(monkeypatch, route("холл", "кабинет 102", brief=BRIEF), words(PITCH), words(PITCH),
                    Answer(parse({"passed": "nothing_to_say"}), "stub"), order="Робот, давай сначала в холл")
    assert gone(ports) == ["кабинет 101", "холл", "кабинет 102"]
    assert said(ports)[-1].endswith(phrases.text(kn.GOAL_RESULT_PHRASES["sell"], done=1, target=3))


def test_trip_without_errands_ends_the_goal(monkeypatch):
    """«Хватит продавать, поезжай в холл»: на месте больше ничего не делают - и о проданном в конце не говорят."""
    ports = selling(monkeypatch, route("склад", "холл"), order="Робот, хватит продавать, поезжай на склад и в холл")
    assert said(ports)[-1] == "Готово. Доехал: склад, холл."


@pytest.mark.parametrize("order, answers", [
    ("Робот, сто второй пропусти, там закрыто", (words(FINE), words(PITCH))),
    ("Робот, давай лучше сразу в холл", (route("холл", brief=BRIEF), words(PITCH))),
])
def test_place_taken_out_of_the_route_is_not_offered_again(monkeypatch, order, answers):
    """Газеты не проданы, места плана кончились: «куда ещё» зовёт в склад, а не туда, откуда маршрут увели."""
    ports = selling(monkeypatch, *answers, Answer(parse({"passed": "nothing_to_say"}), "stub"), order=order,
                    known=("кабинет 101", "кабинет 102", "холл", "склад"))
    [more] = [last_line(asked) for asked in ports.asked if last_line(asked).startswith("[цель маршрута не выполнена")]
    assert kn.GOAL_MORE_FRESH.format(places="склад") in more and "кабинет 102" not in more


def test_where_else_is_never_the_place_to_skip(monkeypatch):
    """Сухой стенд 27.12.2026: «сто первую пропусти, там закрыто», газеты не проданы - и на «куда ещё» модель поехала в
    сто первую. Теперь это нарушение, в подсказке - остальные места карты."""
    class Judged(Checked, Road):
        def waypoints(self):
            return ("кабинет 101", "кабинет 102", "холл", "склад")

    async def main():
        ports = Judged([route("кабинет 101", "кабинет 102", "холл", brief=BRIEF, goal=GOAL), words(PITCH), words(FINE), words(PITCH),
                        route("кабинет 102", brief=BRIEF)])
        order = "Робот, объедь кабинеты и холл и продай три газеты"
        engine = await at_the_stop(ports, await on_the_way(ports, order=order))
        nobody_else(monkeypatch)
        await engine.run(Addressed("Робот, сто второй пропусти, там закрыто", VOICE))
        await drive_on(ports, engine)
        return ports

    ports = asyncio.run(main())
    assert ports.judged[-1] == [kn.VIOLATION_SKIPPED_PLACE] and gone(ports) == ["кабинет 101", "холл"]
    assert kn.SKIPPED_PLACE_HINT in HINTS.values()


# --- слова ------------------------------------------------------------------------------------------------------------

ROUTE = ("столовая", "аудитория 101", "холл")


@pytest.mark.parametrize("text, place", [
    ("Аудиторию сто один пропусти, там закрыто", "аудитория 101"), ("Робот, холл пропускаем", "холл"),
    ("Робот, в холл не заезжай", "холл"), ("в холл не надо, там ремонт", "холл"), ("в холл не надо", "холл"),
    ("в аудиторию сто один не надо", "аудитория 101"), ("в столовую не надо ехать", "столовая"),
    ("в сто первую не ходи, там пара идёт", "аудитория 101"),
])
def test_place_to_skip_is_heard(text, place):
    assert told_to_skip(text, ROUTE) == (place,)


@pytest.mark.parametrize("text", [
    "пропусти меня в столовую", "Робот, подожди, пропусти человека", "Робот, не пропусти холл", "Робот, следующую пропусти",
    "сто первую пропусти и заедь на кухню", "сто первую пропусти, а в холле спроси про газету", "столовую и холл пропусти",
    "лучше в холл, а столовую пропусти", "газету в столовую не надо", "в холле не надо кричать",
    "в холле сегодня никого, газету не надо", "Робот, в холл не езди так быстро", "в холле никого нет",
    "не надо никуда ехать", "Робот, дальше не езди", "не надо", "не", "",
])
def test_other_words_do_not_skip_a_place(text):
    assert told_to_skip(text, ROUTE) == ()


def test_there_is_the_nearest_place_when_there_are_more():
    """«Не надо туда ехать, там никого нет»: ближайшее место; последнее - уже стоп (``turn.halt_by_words``)."""
    text = "не надо туда ехать, там никого нет"
    assert told_to_skip(text, ROUTE) == ("столовая",) and told_to_skip(text, ("холл",)) == ()
    assert told_not_to_go(text)


@pytest.mark.parametrize("text, place", [
    ("Понял, сто первую пропускаю - еду в холл.", ("аудитория 101",)), ("В сто первую не поеду, спасибо!", ("аудитория 101",)),
    ("Хорошо, холл пропущу. Дальше столовая.", ("холл",)), ("В холл не поеду, пока не закончу.", ()),
    ("Понял, не поеду.", ()), ("Столовую и холл пропускаю.", ()), ("Еду в холл.", ()), ("Пропускаю вас!", ()), ("", ()),
])
def test_promise_to_skip_a_place_is_heard(text, place):
    assert says_it_skips(text, ROUTE) == place


def test_ban_that_names_a_place_is_a_ban_too():
    """Одно место из нескольких пропускают, а последнее - уже стоп (``turn.halt_by_words``)."""
    assert told_not_to_go("Робот, в холл не заезжай")
