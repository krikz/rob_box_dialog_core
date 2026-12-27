"""Дела на потом (``later``, ADR-0182): поставить, перечислить, снять и вспомнить в срок.

Живая модель на сухом стенде 27.12.2026, по 12 ответов: на «через пять минут поезжай в столовую» робот обещал словами и ничего не
делал (10-11), на «каждые десять минут объезжай этаж» ехал сразу (10), на «поставь таймер» отвечал «не умею».
"""

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog.command import ToolCall
from rob_box_dialog.respond import ActionResult, phrase_from_result

EVENING = datetime(2026, 12, 27, 19, 40)
TRIP = {"do": "act", "when": "через 5 минут", "what": "поезжай в столовую", "promise": "поеду в столовую"}
KETTLE = {"do": "remind", "when": "через 10 минут", "what": "выключить чайник"}


class Clock:
    """Часы робота: ``now`` - стена, ``steady`` - без скачков."""

    def __init__(self, at=EVENING, zone=None):
        self.now = at.replace(tzinfo=zone).timestamp() if zone else at.timestamp()
        self.jump = 0.0

    def __call__(self):
        return self.now + self.jump

    def steady(self):
        return self.now

    def go(self, **span):
        self.now += timedelta(**span).total_seconds()


def book(clock=None, path="", zone=None):
    clock = clock or Clock()
    return lt.Later(str(path), clock, zone, steady=clock.steady), clock


def said(result):
    return result.said


# -- поставить --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("args, answer", [
    (TRIP, "Через пять минут поеду в столовую."),
    ({**TRIP, "promise": ""}, "Запомнил: через пять минут — поезжай в столовую."),
    (KETTLE, "Напомню через десять минут: выключить чайник."),
    ({"do": "remind", "when": "через час", "what": "про врача"}, "Напомню через час про врача."),
    ({"do": "remind", "when": "завтра в 7 утра", "what": "Пора вставать."}, "Напомню завтра в семь утра: Пора вставать."),
    ({"do": "remind", "when": "каждый день в 21:00", "what": "выпить таблетку"},
     "Буду напоминать каждый день в девять вечера: выпить таблетку."),
    ({"do": "remind", "when": "завтра утром", "what": "про совещание"}, "Напомню завтра в девять утра про совещание."),
    ({"do": "remind", "when": "каждый вечер", "what": "выпить таблетку"}, "Буду напоминать каждый день в семь вечера: выпить таблетку."),
    ({"do": "remind", "when": "в пятницу днём", "what": "про отчёт"}, "Напомню в пятницу в два часа дня про отчёт."),
    ({"do": "timer", "when": "5 минут"}, "Таймер на пять минут поставил."),
    ({"do": "timer", "when": "15", "what": "для пиццы"}, "Таймер для пиццы на пятнадцать минут поставил."),
    ({"do": "act", "when": "каждые 10 минут", "what": "объезжай этаж", "promise": "буду объезжать этаж"},
     "Каждые десять минут буду объезжать этаж, восемь часов подряд. Хватит — скажи «робот, отмени»."),
    ({"do": "act", "when": "каждый час до 23:00", "what": "скажи время", "promise": "буду говорить время"},
     "Каждый час буду говорить время, до одиннадцати вечера. Хватит — скажи «робот, отмени»."),
    ({"do": "act", "when": "каждые 10 минут", "what": "объезжай этаж каждые 10 минут", "promise": "буду объезжать этаж каждые десять минут"},
     "Каждые десять минут буду объезжать этаж, восемь часов подряд. Хватит — скажи «робот, отмени»."),
    ({"do": "act", "when": "через 5 минут", "what": "поезжай в 5 кабинет", "promise": "через пять минут поеду в 5 кабинет"},
     "Через пять минут поеду в 5 кабинет."),
    ({"do": "act", "when": "2026-12-28 09:30", "what": "включи музыку", "promise": "включу музыку"},
     "Завтра в девять тридцать утра включу музыку."),
])
def test_the_time_is_told_by_the_code(args, answer):
    deeds, _ = book()
    assert (deeds.call(args).done, said(deeds.call(args))) == (True, answer)


@pytest.mark.parametrize("args, reason", [
    ({**KETTLE, "when": "когда придёт Маша"}, "later_no_time"), ({**KETTLE, "when": ""}, "later_no_time"),
    ({**KETTLE, "when": "через час после обеда"}, "later_no_time"), ({**KETTLE, "when": "каждые 2 дня в 9"}, "later_no_time"),
    ({**KETTLE, "when": "сегодня в 10 утра"}, "later_past"), ({**KETTLE, "when": "2026-12-27 10:00"}, "later_past"),
    ({**KETTLE, "what": " "}, "later_empty"), ({**TRIP, "when": "каждые 20 секунд"}, "later_often"),
    ({"do": "timer", "when": "побольше"}, "later_no_time"), ({"do": "dance"}, "later_unknown"), ({}, "later_unknown"),
])
def test_what_is_not_clear_is_refused_honestly(args, reason):
    deeds, _ = book()
    reply = deeds.call(args)
    assert (reply.done, reply.reason, deeds.items) == (False, reason, []) and reply.said


def test_the_same_twice_is_one_deed_but_two_timers_are_two():
    deeds, _ = book()
    for args in ({"do": "remind", "when": "завтра в 7 утра", "what": "пора вставать"}, {"do": "timer", "when": "5 минут"}) * 2:
        deeds.call(args)
    assert sorted(deed.kind for deed in deeds.items) == ["remind", "timer", "timer"]


def test_not_more_than_the_robot_can_keep():
    deeds, _ = book()
    for minute in range(lt.MOST):
        assert deeds.call({"do": "timer", "when": f"{minute + 1} минут"}).done
    assert deeds.call({"do": "timer", "when": "30 минут"}).reason == "later_full"


# -- перечислить и снять ----------------------------------------------------------------------------------------------


def full():
    deeds, clock = book()
    for args in (TRIP, {"do": "timer", "when": "5 минут"}, {"do": "remind", "when": "через час", "what": "выключить духовку"},
                 {"do": "remind", "when": "завтра в 7 утра", "what": "пора вставать"}):
        deeds.call(args)
    return deeds, clock


def test_the_list_tells_what_is_left():
    deeds, clock = full()
    clock.go(minutes=2)
    assert said(deeds.call({"do": "list"})) == (
        "Через три минуты поеду в столовую. Таймер на пять минут — ещё три минуты. Через пятьдесят восемь минут напомнить: выключить "
        "духовку. Завтра в семь утра напомнить: пора вставать.")
    clock.go(minutes=2)
    assert said(deeds.call({"do": "list"})).startswith("Через минуту поеду в столовую. Таймер на пять минут — ещё минута.")


def test_nothing_is_planned():
    deeds, _ = book()
    assert [said(deeds.call({"do": do})) for do in ("list", "cancel")] == ["На потом ничего не запланировано."] * 2


@pytest.mark.parametrize("args, heard, left", [
    ({"what": "таймер"}, "", ["act", "remind", "remind"]), ({}, "отмени таймер", ["act", "remind", "remind"]),
    ({"what": "все"}, "отмени таймер", ["act", "remind", "remind"]),  # «все» придумала модель
    ({"what": "столовая"}, "в столовую не надо", ["timer", "remind", "remind"]),
    ({"what": "духовку"}, "не напоминай про духовку", ["act", "timer", "remind"]),
    ({"when": "в 7 утра"}, "отмени будильник на семь", ["act", "timer", "remind"]),
    ({"what": "все"}, "отмени все напоминания", ["act", "timer"]), ({"what": "всё"}, "отмени всё", []),
    ({"what": "поездка в столовую"}, "отмени поездку", ["timer", "remind", "remind"]),  # модель пересказала просьбу
])
def test_the_words_of_the_person_say_what_to_cancel(args, heard, left):
    deeds, _ = full()
    assert deeds.call({"do": "cancel", **args}, heard=heard).done
    assert sorted(deed.kind for deed in deeds.items) == sorted(left)


@pytest.mark.parametrize("args, reason", [({}, "later_which"), ({"what": "напоминание"}, "later_which"), ({"what": "чайник"}, "later_no_such")])
def test_a_doubt_cancels_nothing(args, reason):
    deeds, _ = full()
    reply = deeds.call({"do": "cancel", **args})
    assert (reply.reason, len(deeds.items)) == (reason, 4) and "духовку" in reply.said


ROUND = {"do": "act", "when": "каждые 10 минут", "what": "объезжай этаж", "promise": "буду объезжать этаж"}


@pytest.mark.parametrize("plan, args, heard, answer", [
    (ROUND, {"when": "каждый час", "what": "объезд этажа"}, "давай лучше раз в час",
     "Хорошо: каждый час буду объезжать этаж, следующий раз — через час."),
    (KETTLE, {"when": "в 9 вечера", "what": "чайник"}, "напомни лучше в девять", "Хорошо: сегодня в девять вечера напомнить: выключить чайник."),
    ({"do": "timer", "when": "20 минут"}, {"when": "ещё 5 минут"}, "добавь ещё пять минут", "Хорошо: таймер на двадцать пять минут — ещё двадцать пять минут."),
    ({"do": "timer", "when": "20 минут"}, {"when": "25 минут"}, "добавь ещё пять минут", "Хорошо: таймер на двадцать пять минут — ещё двадцать пять минут."),
    ({"do": "timer", "when": "20 минут"}, {"when": "5 минут"}, "добавь пять минут", "Хорошо: таймер на двадцать пять минут — ещё двадцать пять минут."),
    ({"do": "timer", "when": "20 минут"}, {"when": "10 минут"}, "поставь лучше на десять минут", "Хорошо: таймер на десять минут — ещё десять минут."),
    ({"do": "timer", "when": "20 минут"}, {"when": "5 минут"}, "убавь на пять минут", "Хорошо: таймер на пятнадцать минут — ещё пятнадцать минут."),
    (KETTLE, {"when": "полчаса"}, "отложи на полчаса", "Хорошо: через сорок минут напомнить: выключить чайник."),
    ({**KETTLE, "when": "завтра в 7 утра"}, {"when": "на час позже"}, "давай на час позже", "Хорошо: завтра в восемь утра напомнить: выключить чайник."),
    (KETTLE, {"when": "через час"}, "давай попозже, через час", "Хорошо: через час напомнить: выключить чайник."),
    (ROUND, {"when": "ещё 5 минут"}, "добавь ещё пять минут", "Хорошо: каждые пятнадцать минут буду объезжать этаж, следующий раз — через пятнадцать минут."),
    ({**KETTLE, "when": "завтра в 7 утра"}, {"when": "на полчаса раньше"}, "на полчаса раньше", "Хорошо: завтра в шесть тридцать утра напомнить: выключить чайник."),
])
def test_the_term_is_moved_and_the_deed_stays_one(plan, args, heard, answer):
    """Живая модель 27.12.2026: на «давай лучше раз в час» старое снимала, а нового не ставила - 8 ответов из 12."""
    deeds, _ = book()
    deeds.call(plan)
    assert (said(deeds.call({"do": "move", **args}, heard=heard)), len(deeds.items)) == (answer, 1)


@pytest.mark.parametrize("args, heard, reason", [
    ({"when": "когда-нибудь"}, "давай потом", "later_no_time"), ({"when": "1 час"}, "на час раньше", "later_past"),
    ({"when": "в 8 утра", "what": "совещание"}, "совещание в восемь", "later_no_such"),
])
def test_what_cannot_be_moved_stays_as_it_was(args, heard, reason):
    deeds, _ = book()
    deeds.call(KETTLE)
    before = list(deeds.items)
    assert (deeds.call({"do": "move", **args}, heard=heard).reason, deeds.items) == (reason, before)


def test_a_reminder_is_seen_by_the_one_who_asked_and_the_trip_by_all():
    deeds, _ = book()
    deeds.call(KETTLE, chat="telegram:7")
    deeds.call(TRIP, chat="telegram:7")
    assert "чайник" not in said(deeds.call({"do": "list"})) and "столовую" in said(deeds.call({"do": "list"}))
    assert "чайник" in said(deeds.call({"do": "list"}, chat="telegram:7"))


# -- пора -------------------------------------------------------------------------------------------------------------


def test_the_time_comes_once():
    deeds, clock = book()
    deeds.call(KETTLE, who="Маша")
    deeds.call(TRIP, chat="telegram:7")
    clock.go(minutes=4)
    assert deeds.tick() == ()
    clock.go(minutes=1)
    [trip] = deeds.tick()
    assert (trip.kind, trip.text, trip.say, trip.chat, trip.asked_at) == ("act", "поезжай в столовую", "", "telegram:7", "19:40")
    clock.go(minutes=5)
    [kettle] = deeds.tick()
    assert (kettle.say, kettle.chat, deeds.items, deeds.tick()) == ("Маша, напоминаю: выключить чайник.", "", [], ())


@pytest.mark.parametrize("args, line", [
    ({"do": "timer", "when": "5 минут"}, "Время вышло: пять минут."),
    ({"do": "timer", "when": "5 минут", "what": "пицца"}, "Время вышло: пицца."),
    ({"do": "remind", "when": "через 5 минут", "what": "про врача"}, "Напоминаю про врача."),
])
def test_what_the_robot_says_in_time(args, line):
    deeds, clock = book()
    deeds.call(args)
    clock.go(minutes=5)
    assert [due.say for due in deeds.tick()] == [line]


def test_every_ten_minutes_until_the_term():
    deeds, clock = book()
    deeds.call({"do": "act", "when": "каждые 10 минут до 20:15", "what": "объезжай этаж"})
    rounds = 0
    for _ in range(60):
        clock.go(minutes=1)
        rounds += len(deeds.tick())
    assert (rounds, deeds.items) == (3, []), "19:50, 20:00 и 20:10"


def test_every_day_goes_to_the_next_day():
    deeds, clock = book()
    deeds.call({"do": "remind", "when": "по будням в 21:00", "what": "выпить таблетку"})  # 27.12.2026 - воскресенье
    times = []
    for _ in range(6 * 24 * 9):
        clock.go(minutes=10)
        times += [datetime.fromtimestamp(clock()).strftime("%d.%m %H:%M") for _ in deeds.tick()]
    assert times == [f"{day} 21:00" for day in ("28.12", "29.12", "30.12", "31.12", "01.01", "04.01")]


def test_what_was_missed_is_told_in_the_morning():
    """Робот был выключен: о напоминании говорит, что пропустил, - и не ночью; поездку через полдня не делает."""
    deeds, clock = book()
    deeds.call(KETTLE)
    deeds.call(TRIP)
    clock.go(hours=7)  # 02:40
    assert deeds.tick() == () and len(deeds.items) == 2
    clock.go(hours=6)
    assert [due.say for due in deeds.tick()] == [
        "Пока я был выключен, пропустил напоминание: выключить чайник.",
        "Пока я был выключен, пропустил просьбу: поезжай в столовую."]
    assert deeds.items == []


def test_the_list_survives_the_restart(tmp_path):
    path, clock = tmp_path / "data" / "later.json", Clock()
    book(clock, path)[0].call(KETTLE, chat="telegram:7", who="Маша")
    rows = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps([{**rows[0], "from_the_future": 1}]), encoding="utf-8")
    clock.go(minutes=10)
    [due] = book(clock, path)[0].tick()
    assert (due.say, due.chat) == ("Маша, напоминаю: выключить чайник.", "telegram:7")
    assert json.loads(path.read_text(encoding="utf-8")) == []


def test_a_broken_list_is_an_empty_one(tmp_path):
    path = tmp_path / "later.json"
    path.write_text("{", encoding="utf-8")
    assert book(path=path)[0].items == []


def test_a_jump_of_the_clock_does_not_move_the_wait():
    """Робот включился без сети и узнал время: «через десять минут» остаётся через десять минут."""
    deeds, clock = book()
    deeds.call(KETTLE)
    deeds.tick()
    clock.jump = 5000.0
    assert deeds.tick() == ()
    clock.go(minutes=10)
    assert len(deeds.tick()) == 1


def test_the_hour_is_local():
    """Часы контейнера идут по Гринвичу, а «завтра в семь утра» - по-местному."""
    moscow = ZoneInfo("Europe/Moscow")
    clock = Clock(EVENING, moscow)
    deeds = lt.Later("", clock, moscow, steady=clock.steady)
    assert said(deeds.call({"do": "remind", "when": "в 7 утра", "what": "пора вставать"})) == "Напомню завтра в семь утра: пора вставать."
    clock.now = datetime(2026, 12, 28, 3, 59, tzinfo=timezone.utc).timestamp()
    assert deeds.tick() == ()
    clock.go(minutes=1)
    assert len(deeds.tick()) == 1


# -- робот на проводе зарядки -----------------------------------------------------------------------------------------


JOKE = {"do": "act", "when": "через 5 минут", "what": "расскажи анекдот", "promise": "расскажу анекдот"}


def wired(clock, on):
    return lt.Later("", clock, steady=clock.steady, charging=lambda: on[0])


def test_the_robot_on_the_wire_does_not_ride_by_itself():
    """Просили давно, рядом может никого не быть, и провод он потянет за собой."""
    clock, on = Clock(), [True]
    deeds = wired(clock, on)
    assert said(deeds.call(TRIP)) == "Через пять минут поеду в столовую. Только отключи провод: я на зарядке."
    assert said(deeds.call(JOKE)) == "Через пять минут расскажу анекдот."
    clock.go(minutes=5)
    assert [due.say for due in deeds.tick()] == ["Мне пора ехать, а я на зарядке. Отключи провод и скажи ещё раз.", ""]
    deeds.call(TRIP)
    on[0] = False
    clock.go(minutes=5)
    assert [due.say for due in deeds.tick()] == [""], "провод отключили - едет"


@pytest.mark.parametrize("what, held", [
    ("вернись на точку старта", True), ("объезжай этаж", True), ("найди Машу", True), ("иди за мной", True), ("проводи гостей в холл", True),
    ("найди трек Кино", False), ("поищи в интернете рецепт", False), ("включи музыку", False), ("скажи всем, что пора домой", False),
])
def test_what_is_a_ride(what, held):
    deeds = wired(Clock(), [True])
    assert ("отключи провод" in said(deeds.call({**TRIP, "what": what}))) is held


def test_the_round_waits_for_the_next_time():
    clock, on = Clock(), [True]
    deeds = wired(clock, on)
    deeds.call(ROUND)
    clock.go(minutes=10)
    [due] = deeds.tick()
    assert due.say.startswith("Мне пора ехать, а я на зарядке. Отключи провод — поеду в следующий раз.") and len(deeds.items) == 1
    on[0] = False
    clock.go(minutes=10)
    assert [due.say for due in deeds.tick()] == [""]


# -- проверки на роботе: e2e и стенд ----------------------------------------------------------------------------------


def test_what_was_asked_in_the_checks_ends_with_them(tmp_path):
    """«Каждые десять минут объезжай этаж» со стенда не поедет в бою, а боевые дела ждут конца проверок."""
    path, clock, told = tmp_path / "later.json", Clock(), []
    deeds = lt.Later(str(path), clock, steady=clock.steady, tell=lambda line: told.append(len(json.loads(line))))
    deeds.call(KETTLE)
    deeds.trial(True)
    deeds.trial(True)
    assert (deeds.items, told[-1]) == ([], 0) and "ничего не запланировано" in said(deeds.call({"do": "list"}))
    deeds.call(ROUND)
    assert [deed["kind"] for deed in json.loads(path.read_text(encoding="utf-8"))] == ["remind"], "перезапуск посреди проверок"
    clock.go(minutes=10)
    assert [due.kind for due in deeds.tick()] == ["act"], "напоминание ждёт"
    deeds.trial(False)
    assert ([deed.kind for deed in deeds.items], told[-1]) == (["remind"], 1)
    assert [due.say for due in deeds.tick()] == ["Напоминаю: выключить чайник."]


def test_a_reminder_to_a_chat_is_common(tmp_path):
    """Проверки идут на роботе, а в Telegram живой человек: его напоминание никуда не едет и вслух не звучит."""
    path = tmp_path / "later.json"
    deeds, clock = book(path=path)
    deeds.call(KETTLE, chat="telegram:7")
    deeds.trial(True)
    deeds.call({**KETTLE, "what": "про врача"}, chat="telegram:7")
    deeds.call(TRIP, chat="telegram:7")
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 2
    deeds.trial(False)
    assert [deed.text for deed in deeds.items] == ["выключить чайник", "про врача"]
    clock.go(minutes=10)
    assert [due.chat for due in deeds.tick()] == ["telegram:7"] * 2


def test_the_clock_jumps_for_the_waiting_too():
    deeds, clock = book()
    deeds.call(KETTLE)
    deeds.trial(True)
    deeds.call({"do": "timer", "when": "5 минут"})
    deeds.tick()
    clock.jump = 5000.0
    assert deeds.tick() == ()
    deeds.trial(False)
    assert deeds.tick() == ()
    clock.go(minutes=10)
    assert [due.kind for due in deeds.tick()] == ["remind"]


# -- событие и ход ----------------------------------------------------------------------------------------------------


def test_the_event_comes_through_the_topic_as_it_is():
    due = lt.Due("act", "поезжай в столовую", "", "telegram:7", "19:40")
    assert lt.heard(due.wire()) == due
    assert [lt.heard(line) for line in ("не JSON", "[]", "{}", None)] == [None] * 4


def test_the_turn_of_the_deed():
    ask, line = lt.due_turn(lt.Due("act", "поезжай в столовую", asked_at="19:40")), lt.due_turn(lt.Due("remind", "чай", "Напоминаю: чай."))
    assert (ask.text, ask.source) == ("поезжай в столовую", kn.LATER_SOURCE) and "19:40" in ask.later
    assert (line.text, line.source, line.later) == ("", kn.LATER_SAY_SOURCE, "Напоминаю: чай.")


@pytest.mark.parametrize("reply", [lt.Reply(True, "Таймер на пять минут поставил."), lt.Reply(False, "Это время уже прошло.", "later_past")])
def test_the_phrase_of_the_tool_is_the_answer(reply):
    call = ToolCall(kn.LATER_TOOL, {"do": "timer"})
    result = ActionResult("t1", 0, "personality", call.tool, kn.TOOL_CLASSES[call.tool], reply.data()["status"], reply.reason or None, reply.data())
    assert phrase_from_result(result).text == reply.said


def go(place):
    return ToolCall(kn.TRIP_OFFER_TOOL, {"waypoint": place})


BACK = ToolCall(kn.LATER_TOOL, {"do": "act", "when": "через 10 минут", "what": "вернись на точку старта"})


@pytest.mark.parametrize("actions, dropped", [
    ((go("холл"), BACK, go("точка старта")), (go("точка старта"),)), ((go("холл"), BACK), ()),
    ((go("точка старта"), BACK), ()),  # сперва туда, а через десять минут - ещё раз
    ((BACK, go("холл")), ()), ((ToolCall(kn.LATER_TOOL, {"do": "remind", "what": "точка старта"}), go("точка старта")), ()),
])
def test_a_trip_put_off_does_not_start_at_once(actions, dropped):
    assert lt.put_off(actions) == dropped
