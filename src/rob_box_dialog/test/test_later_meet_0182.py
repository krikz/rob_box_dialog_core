"""Дела до встречи с человеком (``later_meet``, ``later_wait``, ADR-0182): «когда придёт Маша, передай ей…».

Слово владельца 27.12.2026: «делай эти условия, это прям то что надо, не только когда придет Маша, а когда встретишь степаныча то…».
Живая модель до этого обещала словами - «Как только Маша появится, я с ней поздороваюсь» - и ничего не делала (8 из 12).
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_meet, later_plans, later_wait
from rob_box_dialog.later_meet import ANYONE
from rob_box_dialog.later_wait import AGAIN_S, BACK_S, NOBODY_S, WAIT_S, Seen
from rob_box_dialog.tools_view import groups_for
from rob_box_dialog.session import Session

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=3)))
CHAT = "telegram:7"
DINNER = ({"do": "remind", "when": "когда придёт Маша", "what": "ужин в холодильнике"}, "Когда придёт Маша, передай ей, что ужин в холодильнике")
KEYS = ({"do": "act", "when": "когда встретишь Степаныча", "what": "спроси, где ключи", "promise": "спрошу, где ключи"},
        "когда встретишь Степаныча, спроси, где ключи")
FLOWERS = ({"do": "remind", "when": "когда я вернусь", "what": "про цветы"}, "когда я вернусь, напомни про цветы")
ANYBODY = ({"do": "remind", "when": "когда кто-нибудь придёт", "what": "сказать, что пришёл человек"}, "скажи мне, когда кто-нибудь придёт")
WELCOME = ({"do": "act", "when": "когда кто-нибудь придёт", "what": "скажи добро пожаловать", "promise": "буду говорить: добро пожаловать"},
           "каждый раз, когда кто-то заходит, говори добро пожаловать")


class Desk:
    """Робот со списком дел; часы стоят, пока их не двинут."""

    def __init__(self, path="", people=("Маша", "Степаныч", "Саша", "Денчик")):
        self.now, self.lines = NOON.timestamp(), []
        self.book = lt.Later(str(path), lambda: self.now, NOON.tzinfo, steady=lambda: self.now, tell=self.lines.append,
                             people=lambda: people)

    def ask(self, deed, chat="", who=""):
        args, heard = deed
        return self.book.call(args, chat, who, heard)

    def comes(self, name="", away=1e6, here=0.0, aliases=()):
        return [due.say or due.text for due in self.book.met(Seen(name, aliases, away, here))]

    def plans(self, chat=""):
        return [plan.title for plan in lt.planned(self.book.items, self.book._time, chat)]


# -- кого ждать -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said, who, told", [
    ("когда придёт Маша", "Маша", "когда придёт Маша"), ("когда ты встретишь Степаныча", "Степаныча", "когда встречу Степаныча"),
    ("как только увидишь Петра Сергеевича", "Петра Сергеевича", "как только увижу Петра Сергеевича"),
    ("при встрече со Степанычем", "Степанычем", "при встрече со Степанычем"), ("когда Маша вернётся с обеда", "Маша", "когда Маша вернётся с обеда"),
    ("когда придёт Пётр Сергеевич из бухгалтерии", "Пётр Сергеевич", "когда придёт Пётр Сергеевич из бухгалтерии"),
    ("когда ко мне придёт мой брат", "брат", "когда к тебе придёт твой брат"), ("если тебе попадётся Маша", "Маша", "если мне попадётся Маша"),
    ("когда маша придет", "маша", "когда маша придет"), ("когда кто-нибудь придёт", ANYONE, "когда кто-нибудь придёт"),
    ("если кто войдёт", ANYONE, "если кто войдёт"), ("когда придут гости", ANYONE, "когда придут гости"),
    ("когда она придёт", "", "когда она придёт"), ("когда придут Маша и Петя", "Маша и Петя", "когда придут Маша и Петя"),
    ("когда ко мне придут", ANYONE, "когда к тебе придут"), ("если меня будут искать", ANYONE, "когда кто-нибудь придёт"),
    ("если меня будет искать Маша", "Маша", "если тебя будет искать Маша"), ("когда придёт Всеволод", "Всеволод", "когда придёт Всеволод"),
    ("когда придёт Песков", "Песков", "когда придёт Песков"), ("когда увидите Машу", "Машу", "когда увижу Машу"),
])
def test_who_is_waited_for(said, who, told):
    met = later_meet.meeting(said)
    assert (met.who, met.said, met.me) == (who, told, False)


@pytest.mark.parametrize("said, told", [
    ("когда я вернусь", "когда вернёшься"), ("когда вернусь", "когда вернёшься"), ("когда увидишь меня", "когда увижу тебя"),
    ("когда я приеду из магазина", "когда приедешь из магазина"),
])
def test_the_one_who_asks_comes_back(said, told):
    met = later_meet.meeting(said)
    assert (met.me, met.back, met.said) == (True, True, told)


@pytest.mark.parametrize("said", [
    "когда Маша уйдёт", "когда закипит чайник", "когда приедешь в столовую", "когда мы придём в холл", "когда придёт посылка",
    "когда придёт время обеда", "когда все придут", "если Маша не придёт", "когда придёт кто-то незнакомый", "через час", "в семь утра",
    "когда придёт кошка", "когда появится возможность", "когда зайдёт солнце", "", "когда",
])
def test_what_the_robot_would_not_notice_is_not_a_meeting(said):
    assert later_meet.meeting(said) is None


@pytest.mark.parametrize("text", [
    DINNER[1], KEYS[1], FLOWERS[1], ANYBODY[1], WELCOME[1], "когда придёт маша передай ей что ужин в холодильнике",
    "когда встретишь степаныча спроси где ключи", "расскажи Маше анекдот, когда она придёт", "Если увидишь Машу, пусть она мне позвонит",
    "как увидишь петра сергеевича поздравь его с днём рождения", "Завтра, когда придёт Степаныч, напомни ему про отчёт",
    "следи за дверью и скажи, если кто войдёт", "когда игорь придёт поставь чайник",
])
def test_the_request_opens_the_tool(text):
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert later_meet.waits(text) and kn.LATER_GROUP in groups_for(snapshot, text)


@pytest.mark.parametrize("text", [
    "Когда придёт Маша?", "а когда Маша вернётся?", "Робот, когда придёт Маша", "когда Маша уйдёт, выключи музыку",
    "когда приедешь в столовую, скажи всем привет", "поезжай в холл, а когда вернёшься, расскажи анекдот",
    "расскажи, как люди приходят к успеху", "как пройти в библиотеку", "ты видел, как пришла Маша", "расскажи анекдот",
])
def test_a_question_and_a_trip_do_not_wait(text):
    assert not later_meet.waits(text)


def test_sleep_is_not_seen_but_is_told():
    """«Когда Маша уснёт, выключи музыку» - «Как уснёт, выключу»: без тула модель обещала бы, а он скажет, что такого не заметит."""
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert kn.LATER_GROUP in groups_for(snapshot, "когда Маша уснёт, выключи музыку")
    assert kn.LATER_GROUP not in groups_for(snapshot, "если хочешь, спой")


# -- поставить --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("deed, who, answer", [
    (DINNER, "", "Когда придёт Маша, передам: ужин в холодильнике."), (KEYS, "", "Когда встречу Степаныча, спрошу, где ключи."),
    (FLOWERS, "Саша", "Когда вернёшься, напомню про цветы."), (ANYBODY, "", "Когда кто-нибудь придёт, скажу тебе."),
    (WELCOME, "", "Каждый раз, когда кто-нибудь придёт, буду говорить: добро пожаловать. И так всю неделю. Хватит раньше — скажи «робот, отмени»."),
    (({"do": "act", "when": "когда придёт Маша", "what": "поздоровайся с ней", "promise": "поздороваюсь с Машей, когда она придёт"}, ""), "",
     "Когда придёт Маша, поздороваюсь с Машей."),
    (({"do": "act", "when": "когда увидишь Машу", "what": "поздоровайся с ней", "promise": "как увижу Машу — поздороваюсь"}, ""), "",
     "Когда увижу Машу, поздороваюсь."),
    (({"do": "act", "when": "когда придёт Маша", "what": "включи музыку"}, ""), "", "Запомнил: когда придёт Маша — включи музыку."),
    (({"do": "remind", "when": "когда придёт Маша", "what": "отдать Маше книгу"}, "когда придёт Маша, напомни мне отдать ей книгу"), "Саша",
     "Когда придёт Маша, напомню тебе: отдать Маше книгу."),
    (({"do": "remind", "when": "когда придёт Маша", "what": "напомни ей позвонить врачу"}, "напомни Маше, когда придёт, позвонить врачу"), "",
     "Когда придёт Маша, напомню: позвонить врачу."),
    (({"do": "remind", "when": "завтра, когда придёт Степаныч", "what": "напомнить про отчёт"}, ""), "",
     "Завтра, когда придёт Степаныч, напомню про отчёт."),
    (({"do": "remind", "when": "вечером, когда придёт Маша", "what": "ужин в духовке"}, ""), "", "Сегодня вечером, когда придёт Маша, передам: ужин в духовке."),
    (({"do": "act", "when": "когда придёт Маша", "what": "скажи, что она пришла", "promise": "скажу"}, "скажи, когда придёт Маша"), "",
     "Когда придёт Маша, скажу тебе."),
    (({"do": "timer", "when": "когда придёт Маша"}, "скажи, когда придёт Маша"), "", "Когда придёт Маша, скажу тебе."),
    (({"do": "act", "when": "когда встретишь Дениса", "what": "скажи хозяину, что пришёл Денис", "promise": "скажу, как только увижу Дениса"},
      "как только увидишь Дениса, скажи мне"), "", "Когда встречу Дениса, скажу тебе."),
    (({"do": "act", "when": "когда придёт Маша", "what": "позови меня", "promise": "позову тебя, как только её увижу"}, ""), "",
     "Когда придёт Маша, позову тебя."),
    (({"do": "remind", "what": "ужин в холодильнике"}, DINNER[1]), "", "Когда придёт Маша, передам: ужин в холодильнике."),  # модель потеряла when
])
def test_the_robot_repeats_whom_it_waits_for(deed, who, answer):
    assert Desk().ask(deed, who=who).said == answer


@pytest.mark.parametrize("deed, who, reason", [
    (FLOWERS, "", "later_who_you"),
    (({"do": "remind", "when": "когда придёт Маша", "what": "я задержусь"}, "когда придёт Маша, передай ей, что я задержусь"), "", "later_from_whom"),
    (({"do": "remind", "when": "когда придёт Маша", "what": "что ты задержишься"}, "передай Маше, что я задержусь, когда она придёт"), "",
     "later_from_whom"),
    (({"do": "remind", "when": "когда она придёт", "what": "ужин"}, ""), "", "later_who"),
    (({"do": "remind", "when": "когда кто-нибудь придёт", "what": "ужин готов"}, "передай ей, что ужин готов, когда она придёт"), "", "later_who"),
    (({"do": "remind", "when": "когда придут Маша и Петя", "what": "обед в час"}, ""), "", "later_one"),
    (({"do": "act", "when": "когда Маша уснёт", "what": "выключи музыку"}, ""), "", "later_event"),
    (({"do": "act", "when": "когда кто-нибудь придёт", "what": "скажи, что этот человек в столовой", "promise": "скажу, что он в столовой"},
      "если меня будут искать, скажи, что я в столовой"), "", "later_from_whom"),
    (({"do": "remind", "when": "когда увижу Машу", "what": "позвонить тебе"}, "если увидишь Машу, пусть она мне позвонит"), "", "later_from_whom"),
])
def test_what_is_missing_is_asked(deed, who, reason):
    desk = Desk()
    reply = desk.ask(deed, who=who)
    assert (reply.done, reply.reason, desk.book.items) == (False, reason, []) and reply.said


@pytest.mark.parametrize("what, told, line", [
    ("ты задержишься", "я задержусь", "Маша, Саша просит передать: я задержусь."), ("Саша задержится", "Саша задержится", "Маша, просили передать: Саша задержится."),
    ("Саша просил передать, что он задержится", "Саша просил передать, что он задержится", "Маша, Саша просил передать, что он задержится."),
])
def test_the_words_about_oneself_stay_his(what, told, line):
    """«Передай ей, что я задержусь» модель пересказывает: «ты задержишься» - Маша поняла бы, что задержится она."""
    desk = Desk()
    reply = desk.ask(({"do": "remind", "when": "когда придёт Маша", "what": what}, "когда придёт Маша, передай ей, что я задержусь"), who="Саша")
    assert reply.said == f"Когда придёт Маша, передам: {told}." and desk.comes("Маша") == [line]


def test_the_first_words_are_kept_when_the_name_is_told():
    """«От кого передать?» - «Саша»: модель пересказала просьбу («ты задержишься, от Саши»), а записана прежняя."""
    desk = Desk()
    late = {"do": "remind", "when": "когда придёт Маша", "what": "я задержусь"}
    assert desk.ask((late, "когда придёт Маша, передай ей, что я задержусь")).reason == "later_from_whom"
    for what in ("ты задержишься", "от Саши: он задержится", "тому, кто ищет Сашу: Саша задержится"):
        assert desk.book.call({**late, "what": what}, heard="Саша").said == "Когда придёт Маша, передам: я задержусь."
    assert desk.comes("Маша") == ["Маша, Саша просит передать: я задержусь."]
    desk.ask((late, "когда придёт Маша, передай ей, что я задержусь"))
    assert desk.book.call({"do": "act", "when": "когда вернёшься", "what": "передай"}, heard="Саша").said == "Когда придёт Маша, передам: я задержусь."
    desk.ask((late, "когда придёт Маша, передай ей, что я задержусь"))
    assert desk.book.call({**late, "what": "Саша задержится"}, heard="Саша").said == "Когда придёт Маша, передам: Саша задержится."
    desk.ask((late, "когда придёт Маша, передай ей, что я задержусь"))
    desk.now += 3600
    assert desk.book.call(FLOWERS[0], heard="Саша").said == "Когда вернёшься, напомню про цветы.", "прошёл час - это уже о другом"


@pytest.mark.parametrize("heard", ["Саша", "меня зовут Саша", "я Саша"])
def test_the_name_is_in_the_answer(heard):
    desk = Desk()
    assert desk.book.call(FLOWERS[0], heard=heard).said == "Когда вернёшься, напомню про цветы." and desk.book.items[0].who == "Саша"


def test_a_stranger_is_asked_to_introduce_himself():
    """Степаныча робот не знает: дело берёт и говорит честно. Списка лиц нет - не гадает."""
    assert "в лицо я этого человека пока не знаю" in Desk(people=("Маша",)).ask(KEYS).said
    assert "узнаю по голосу" in Desk(people=("Маша",)).ask(FLOWERS, who="Саша").said
    assert "не знаю" not in Desk(people=None).ask(KEYS).said + Desk(people=()).ask(ANYBODY).said


# -- встретил ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("deed, who, name, line", [
    (DINNER, "", "Маша", "Маша, просили передать: ужин в холодильнике."), (DINNER, "Саша", "Маша", "Маша, Саша просит передать: ужин в холодильнике."),
    (DINNER, "", "Мария", "Мария, просили передать: ужин в холодильнике."), (FLOWERS, "Саша", "Саша", "Саша, напоминаю про цветы."),
    (ANYBODY, "", "", "Здесь кто-то есть. Сообщаю, как просили."), (ANYBODY, "", "Маша", "Маша здесь. Сообщаю, как просили."),
    (({"do": "remind", "when": "когда придёт Маша", "what": "отдать ей книгу"}, "когда придёт Маша, напомни мне отдать ей книгу"), "Саша", "Маша",
     "Маша здесь. Саша, напоминаю: отдать ей книгу."),
    (({"do": "remind", "when": "когда кто-нибудь придёт", "what": "я в столовой"}, "если кто придёт, скажи, что я в столовой"), "Саша", "",
     "Саша просит передать: я в столовой."),
    (({"do": "remind", "when": "когда придёт Саша", "what": "привет"}, "когда придёт Саша, передай ему привет"), "Саша", "Саша",
     "Саша, просили передать: привет."),
])
def test_the_code_says_it_to_the_one_who_came(deed, who, name, line):
    desk = Desk()
    desk.ask(deed, who=who)
    desk.now += 3600
    assert desk.comes(name) == [line] and desk.comes(name) == [], "второй раз не говорит"


def test_the_request_is_done_by_the_model_and_told_who_is_here():
    desk = Desk()
    desk.ask(KEYS, who="Саша")
    desk.now += 86400
    (due,) = desk.book.met(Seen("Степаныч", (), 3600.0, 1.0))
    turn = lt.due_turn(lt.heard(due.wire()))
    assert (turn.source, turn.text) == (kn.LATER_SOURCE, "спроси, где ключи")
    assert "28.12 в 12:00 (просит Саша)" in turn.later and "Степаныч сейчас перед тобой" in turn.later


def test_another_person_is_not_the_one():
    desk = Desk()
    desk.ask(DINNER)
    assert desk.comes("Миша") == desk.comes("") == [] and len(desk.book.items) == 1


def test_the_nickname_is_known_but_not_said():
    """Человека без имени робот зовёт кличкой - другим, но не ему (ADR-0164)."""
    desk = Desk(people=("Седой усач",))
    desk.ask(({"do": "remind", "when": "когда придёт Седой усач", "what": "ключи у вахтёра"}, ""))
    assert desk.comes("", aliases=("Седой усач",)) == ["Просили передать: ключи у вахтёра."]


@pytest.mark.parametrize("away, here, comes", [
    (BACK_S + 1, 1.0, True), (BACK_S - 30, 1.0, False),  # отвернулся - ещё не ушёл
    (5000.0, 700.0, False),  # пришёл ещё до просьбы и стоит здесь
])
def test_back_means_he_was_gone(away, here, comes):
    desk = Desk()
    desk.ask(FLOWERS, who="Саша")
    desk.now += 600
    assert bool(desk.comes("Саша", away, here)) is comes


def test_anyone_is_not_the_one_who_asked_and_not_the_one_who_stays():
    desk = Desk()
    desk.ask(ANYBODY, who="Саша")
    desk.now += 600
    assert desk.comes("Саша") == [] and desk.comes("", away=NOBODY_S - 1) == [] and desk.comes("", here=900.0) == []
    assert desk.comes("", away=NOBODY_S, here=3.0) == ["Здесь кто-то есть. Сообщаю, как просили."]


def test_every_time_is_once_a_visit():
    desk = Desk()
    desk.ask(({**DINNER[0]}, "каждый раз, когда приходит Маша, говори ей, что ужин в холодильнике"))
    desk.now += 60
    assert desk.comes("Маша") and not desk.comes("Маша", here=1.0), "она ещё здесь"
    desk.now += 3600
    assert not desk.comes("Маша", away=AGAIN_S - 1), "вышла на минуту"
    assert desk.comes("Маша", away=AGAIN_S) and len(desk.book.items) == 1
    desk.now += WAIT_S
    assert desk.book.tick() == () and desk.book.items == [], "неделя вышла"


def test_tomorrow_is_not_today():
    desk = Desk()
    desk.ask(({"do": "remind", "when": "завтра, когда придёт Степаныч", "what": "про отчёт"}, ""))
    desk.now += 3600
    assert desk.comes("Степаныч") == []
    desk.now += 86400
    assert desk.comes("Степаныч") == ["Степаныч, просили напомнить про отчёт."]


def test_the_trip_waits_for_the_plug():
    desk = Desk()
    desk.book._charging = lambda: True
    reply = desk.ask(({"do": "act", "when": "когда придёт Маша", "what": "поезжай в столовую", "promise": "поеду в столовую"}, ""))
    assert "отключи провод" in reply.said and "а я на зарядке" in desk.comes("Маша")[0]


# -- чат --------------------------------------------------------------------------------------------------------------


def test_the_chat_is_told_that_it_is_done():
    desk = Desk()
    assert desk.ask(DINNER, CHAT).said == "Когда придёт Маша, передам: ужин в холодильнике."
    aloud, report = desk.book.met(Seen("Маша", (), 1e6, 0.0))
    assert (aloud.chat, aloud.say) == ("", "Маша, просили передать: ужин в холодильнике.")
    assert (report.chat, report.say) == (CHAT, "Маша здесь. Передал: ужин в холодильнике.")


def test_the_chat_is_told_who_came():
    desk = Desk()
    assert desk.ask(ANYBODY, CHAT).said == "Когда кто-нибудь придёт, напишу сюда."
    desk.now += 60
    (due,) = desk.book.met(Seen("", (), 1e6, 3.0))
    assert (due.chat, due.say) == (CHAT, "Здесь кто-то есть. Сообщаю, как просили.")


def test_the_request_of_the_chat_is_said_aloud():
    desk = Desk()
    desk.ask(({"do": "act", "when": "когда придёт Маша", "what": "расскажи ей анекдот", "promise": "расскажу"}, ""), CHAT)
    (due,) = desk.book.met(Seen("Маша", (), 1e6, 0.0))
    assert due.chat == CHAT and "say_aloud" in lt.due_turn(due).later


def test_the_week_is_over():
    """В чат - честно; вслух говорить уже некому, но сутки робот помнит, что не дождался."""
    desk = Desk()
    desk.ask(DINNER, CHAT)
    desk.ask(DINNER)
    desk.now += WAIT_S
    (due,) = desk.book.tick()
    assert (due.chat, due.say) == (CHAT, "Неделю ждал и не дождался: когда придёт Маша, передам: ужин в холодильнике.")
    assert desk.plans() == ["не дождался: когда придёт Маша, передам: ужин в холодильнике"] and desk.comes("Маша") == []
    desk.now += 86400
    assert desk.book.tick() == () and desk.book.items == []


# -- что запланировано и что сделано ----------------------------------------------------------------------------------


def test_did_you_tell_her_is_answered_by_the_list():
    desk = Desk()
    desk.ask(DINNER)
    assert desk.plans() == ["когда придёт Маша, передам: ужин в холодильнике"]
    desk.now += 12000
    desk.comes("Маша")
    assert desk.plans() == ["уже сделано в 15:20, встретил: Маша — когда придёт Маша, передам: ужин в холодильнике"]
    ports = type("Ports", (), {"planned": lambda self: lt.planned(desk.book.items, desk.book._time)})()
    assert later_plans.known(ports) == () and later_plans.titles(ports) == desk.plans(), "отменять уже нечего"
    assert desk.book.call({"do": "list"}).said == "На потом ничего не запланировано."
    desk.now += 86400
    assert desk.book.tick() == () and desk.book.items == []


@pytest.mark.parametrize("args, heard", [
    ({"what": "Маша"}, "когда Маша придёт, не надо ей ничего говорить"), ({"when": "когда придёт Маша"}, "отмени"),
    ({"what": "ужин"}, "не говори ей про ужин"), ({"what": "все"}, "отмени всё"),
])
def test_the_meeting_is_cancelled_by_any_words(args, heard):
    desk = Desk()
    desk.ask(DINNER)
    assert desk.book.call({"do": "cancel", **args}, heard=heard).done and desk.book.items == []


def test_another_person_or_time_instead():
    desk = Desk()
    desk.ask(DINNER)
    assert desk.book.call({"do": "move", "when": "когда придёт Степаныч", "what": "ужин"}).said == (
        "Хорошо: когда придёт Степаныч, передам: ужин в холодильнике.")
    assert desk.comes("Маша") == [] and desk.comes("Степаныч") != []
    desk.ask(DINNER)
    assert desk.book.call({"do": "move", "when": "ещё 5 минут", "what": "ужин"}, heard="добавь ещё пять минут").reason == "later_no_time"


def test_the_same_request_is_one_deed():
    desk = Desk()
    desk.ask(DINNER)
    desk.ask(DINNER)
    assert len(desk.book.items) == 1
    desk.comes("Маша")
    desk.ask(DINNER)
    assert len([deed for deed in desk.book.items if not deed.done]) == 1 and desk.comes("Маша"), "сделанное новому не мешает"


# -- что он ответил ---------------------------------------------------------------------------------------------------


def answers(desk, name="Степаныч", said="ключи у вахтёра"):
    return desk.book.met(Seen(name, said=said))


def test_the_answer_goes_to_the_one_who_asked():
    """«Когда встретишь Степаныча, спроси, где ключи» - и робот обещал Степанычу: «Кто спрашивал — передам»."""
    desk = Desk()
    desk.ask(KEYS, who="Саша")
    desk.comes("Степаныч")
    desk.now += 20
    assert answers(desk) == ()
    assert desk.plans() == ["когда придёт Саша, передам: Степаныч отвечает: ключи у вахтёра",
                            "уже сделано в 12:00, встретил: Степаныч, ответ: «ключи у вахтёра» — когда встречу Степаныча, спрошу, где ключи"]
    desk.now += 3600
    assert desk.comes("Саша") == ["Саша, Степаныч отвечает: ключи у вахтёра."]


def test_the_answer_goes_to_the_chat_at_once():
    """Чат ответа не услышит: спрашивает сам робот, а не агент чата, и шлёт, что ответили."""
    desk = Desk()
    desk.ask(KEYS, CHAT)
    (due,) = desk.book.met(Seen("Степаныч", (), 1e6, 0.0))
    assert (due.chat, due.report) == ("", CHAT) and "просят из чата" in lt.due_turn(due).later
    (reply,) = answers(desk)
    assert (reply.chat, reply.say) == (CHAT, "Степаныч отвечает: ключи у вахтёра.")


def test_an_answer_for_nobody_is_kept_for_the_question():
    """Кто просил, робот не знает - скажет на «что ответил Степаныч?»."""
    desk = Desk()
    desk.ask(KEYS)
    desk.comes("Степаныч")
    assert answers(desk) == () and "ответ: «ключи у вахтёра»" in desk.plans()[0]
    assert all(deed.done for deed in desk.book.items)


@pytest.mark.parametrize("name, late", [("Маша", 0), ("Степаныч", 600)])
def test_other_words_are_not_the_answer(name, late):
    desk = Desk()
    desk.ask(KEYS, who="Саша")
    desk.comes("Степаныч")
    desk.now += late
    before = list(desk.book.items)
    assert answers(desk, name) == () and desk.book.items == before


def test_an_unknown_one_answers_too():
    desk = Desk()
    desk.ask(({"do": "act", "when": "когда кто-нибудь придёт", "what": "спроси, кого он ищет", "promise": "спрошу"}, ""), CHAT)
    desk.now += 60
    desk.comes()
    (reply,) = answers(desk, "", "Ищу бухгалтерию.")
    assert reply.say == "Человек, имени не знаю, отвечает: Ищу бухгалтерию."


# -- список переживает всё -------------------------------------------------------------------------------------------


def test_the_restart_keeps_the_meeting(tmp_path):
    Desk(tmp_path / "later.json").ask(DINNER)
    assert Desk(tmp_path / "later.json").comes("Маша") == ["Маша, просили передать: ужин в холодильнике."]


def test_the_clock_jumps_and_the_meeting_waits_on():
    """Робот включился без сети: часы прыгнули на годы - неделя ожидания от этого не вышла."""
    desk = Desk()
    steady = [0.0]
    desk.book._time._steady = lambda: steady[0]
    desk.book._time.jumped()
    desk.ask(FLOWERS, who="Саша")
    desk.now += 5e8
    assert desk.book.tick() == () and len(desk.book.items) == 1
    desk.now, steady[0] = desk.now + 600, 600.0
    assert desk.comes("Саша", away=500.0) == ["Саша, напоминаю про цветы."]


def test_the_checks_do_not_speak_to_the_people(tmp_path):
    """Дело стенда в бой не переходит; просьба из чата, что звучит вслух, - тоже боевая и ждёт."""
    desk = Desk()
    desk.ask(DINNER, CHAT)
    desk.ask(ANYBODY, CHAT)
    desk.book.trial(True)
    assert [deed.text for deed in desk.book.items] == [""], "сообщить в чат - можно, говорить вслух - нет"
    desk.ask(KEYS)
    desk.book.trial(False)
    assert sorted(deed.text for deed in desk.book.items) == ["", "ужин в холодильнике"]


@pytest.mark.parametrize("line", [None, "", "{", "7", "[]", "{}", '{"name": "Маша"}', '{"name": "Маша", "aliases": 5, "away": 1, "here": 1}'])
def test_a_broken_line_is_nobody(line):
    assert later_wait.seen_of(line) is None


def test_the_line_goes_there_and_back():
    seen = Seen("Маша", ("Рыжая",), 12.5, 3.0)
    assert later_wait.seen_of(seen.wire()) == seen and json.loads(seen.wire())["name"] == "Маша"
