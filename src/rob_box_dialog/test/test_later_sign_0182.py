"""Дела до поднятой руки (``later_sign``, ADR-0182): «когда подниму руку, подъезжай», «когда помашу, сфотографируй нас»."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_events, later_sign, phrases
from rob_box_dialog.later_wait import Seen, seen_of
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import groups_for

NOON = datetime(2027, 1, 2, 12, 0, tzinfo=timezone(timedelta(hours=3)))
CHAT = "telegram:7"
MINE = "когда поднимешь руку выше головы"
OURS = "когда поднимете руки выше головы"
ANYBODY = "когда кто-нибудь поднимет руку выше головы"
FAR = "Только не вплотную: руку над головой вижу метров с двух."


class Robot:
    """Робот со списком дел. ``sees`` - различает ли он руки."""

    def __init__(self, sees=True):
        self.now = NOON.timestamp()
        self.book = lt.Later("", lambda: self.now, NOON.tzinfo, steady=lambda: self.now, sees=lambda: sees)

    def ask(self, when, what="подъедь ко мне", do="act", promise="подъеду к тебе", chat="", heard=""):
        return self.book.call({"do": do, "when": when, "what": what, "promise": promise}, chat, "", heard).said

    def shown(self, away=1e6, here=0.0):
        return self.book.met(Seen("*hand_up", (), away, here))


@pytest.mark.parametrize(
    "said, told",
    [
        ("когда подниму руку", MINE),
        ("когда я подниму руку вверх", MINE),
        ("когда ты поднимешь руку", MINE),
        ("как только подниму ладонь", MINE),
        ("когда вскину руку", MINE),
        ("когда помашу", MINE),
        ("когда помашу тебе рукой", MINE),
        ("когда машу рукой", MINE),
        ("когда махну рукой", MINE),
        ("когда подам знак", MINE),
        ("когда мы поднимем руки", OURS),
        ("когда помашем тебе", OURS),
        ("когда кто-нибудь поднимет руку", ANYBODY),
        ("если кто-то поднимет руку", ANYBODY),
        ("когда Маша поднимет руку", ANYBODY),
        ("когда ребёнок помашет рукой", ANYBODY),
        ("когда увидишь поднятую руку", ANYBODY),
        ("когда увидишь руку над головой", ANYBODY),
        ("к тому, кто поднимет руку", ANYBODY),
    ],
)
def test_the_robot_says_what_sign_it_waits_for(said, told):
    """Машут и у лица, и коротко - этого он не разберёт; поэтому обещает то, что увидит."""
    met = later_events.awaited(said, told=True)
    assert (met.who, met.said, met.again) == ("*hand_up", told, False)
    assert later_sign.is_sign(met.who) and later_events.of_dialogue(met.who) and not later_events.is_thing(met.who)


@pytest.mark.parametrize(
    "said",
    [
        "когда опущу руку",
        "когда подниму трубку",
        "когда подниму тебя",
        "когда поднимется ветер",
        "когда помою руки",
        "если кто-то поднимет руку на ребёнка",
        "когда махну на всё рукой",
        "когда не подниму руку",
        "когда приедет машина",
        "когда поднимется руководитель",
        "когда дам денег",
    ],
)
def test_what_is_not_a_sign(said):
    met = later_events.awaited(said, told=True)
    assert met is None or met.who != "*hand_up"


@pytest.mark.parametrize(
    "said, who",
    [
        ("когда придёт Маша", "Маша"),
        ("когда увидишь Машу", "Машу"),
        ("когда увидишь кошку", "*cat"),
        ("когда хлопну в ладоши", "*clap"),
        ("когда я скажу вечеринка", "*said вечеринка"),
        ("когда все уйдут", "*left"),
    ],
)
def test_what_was_waited_for_before_is_as_it_was(said, who):
    assert later_events.awaited(said, told=True).who == who


@pytest.mark.parametrize(
    "text, rest",
    [
        ("когда я подниму руку подъезжай ко мне", "подъезжай ко мне"),
        ("сфотографируй нас когда мы поднимем руки", "сфотографируй нас"),
        ("когда помашу рукой, включи музыку", "включи музыку"),
        ("подъезжай к тому, кто поднимет руку", "подъезжай к нему"),
        ("сфотографируй того кто помашет рукой", "сфотографируй его"),
    ],
)
def test_the_request_without_the_condition(text, rest):
    assert later_events.without(text) == rest


@pytest.mark.parametrize(
    "text, waits",
    [
        ("Робот, когда я подниму руку, подъезжай ко мне", True),
        ("робот если кто-нибудь поднимет руку подойди к нему", True),
        ("Робот, каждый раз, когда помашу, подъезжай", True),
        ("Робот, подъезжай к тому, кто поднимет руку", True),
        ("Робот, подъезжай к тому, кто стоит у окна", False),
        ("Робот, кто поднял руку?", False),
        ("Робот, подними руку", False),
    ],
)
def test_the_request_opens_the_tool(text, waits):
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert (later_events.waits(text), kn.LATER_GROUP in groups_for(snapshot, text)) == (waits, waits)


def test_the_robot_comes_when_the_hand_goes_up():
    robot = Robot()
    assert robot.ask("когда подниму руку") == f"Когда поднимешь руку выше головы, подъеду к тебе. {FAR}"
    (due,) = robot.shown()
    assert (due.text, due.here, due.chat) == ("подъедь ко мне", "Вижу поднятую руку.", "")
    assert lt.due_turn(due).later == kn.LATER_HAPPENED_NOTE.format(asked="в 12:00", by="", what="Вижу поднятую руку")
    assert robot.shown() == (), "один раз просили - один раз и подъедет"


def test_the_hand_that_was_up_before_the_request_does_not_count():
    robot = Robot()
    robot.now += 100
    robot.ask("когда подниму руку")
    robot.now += 5
    assert robot.shown(here=20.0) == ()
    assert len(robot.shown(away=3.0)) == 1


def test_people_are_looked_at_only_while_a_hand_is_waited_for():
    """Позу людей считает ускоритель, и только пока её слушают: без дела до поднятой руки слушать незачем."""
    robot = Robot()
    robot.ask("когда увидишь кошку", "сказать", "remind", "")
    assert not later_sign.awaited(robot.book.items)
    robot.ask("когда подниму руку")
    assert later_sign.awaited(robot.book.items)
    robot.shown()
    assert not later_sign.awaited(robot.book.items)


def test_every_time_means_every_hand():
    """Собака лает с перерывами, а рука - просьба: поднял ещё раз через минуту - робот подъедет ещё раз."""
    robot = Robot()
    said = robot.ask("каждый раз, когда подниму руку")
    assert said.startswith("Каждый раз, когда поднимешь руку выше головы, подъеду к тебе.")
    assert len(robot.shown()) == 1
    robot.now += 4
    assert robot.shown(here=4.5) == (), "та же рука"
    robot.now += 60
    assert len(robot.shown(away=55.0)) == 1


def test_the_hand_that_is_still_up_is_the_same_hand():
    """Живой прогон 01.01.2027: знак дошёл за 0,03 с, повтор о нём - за 0,05, а ``here`` округлено: началась рука будто позже, чем робот
    тронулся, и он поехал бы дважды."""
    robot = Robot()
    robot.ask("каждый раз, когда подниму руку")
    robot.now += 10.03
    assert len(robot.shown(away=10.0, here=0.0)) == 1
    robot.now += 4.17
    assert robot.shown(away=10.0, here=4.1) == ()
    robot.now += 4.0
    assert len(robot.shown(away=3.0, here=0.0)) == 1, "опустил и поднял снова"


def test_only_told_that_somebody_raised_a_hand():
    robot = Robot()
    said = robot.ask("когда кто-нибудь поднимет руку", "сказать, что подняли руку", "remind", chat=CHAT)
    assert said == f"Когда кто-нибудь поднимет руку выше головы, напишу сюда. {FAR}"
    (due,) = robot.shown()
    assert (due.say, due.chat) == ("Вижу поднятую руку. Сообщаю, как просили.", CHAT)


def test_a_robot_that_does_not_see_hands_says_so():
    robot = Robot(sees=False)
    assert robot.ask("когда подниму руку") == "Рук я сейчас не различаю. Придумай условное слово — его услышу."
    assert robot.book.items == []
    assert robot.ask("когда увидишь кошку", "сказать", "remind", "") == "Когда увижу кошку, скажу тебе."


def test_where_in_the_frame_the_hand_is_goes_with_the_sign():
    seen = Seen("*hand_up", place=-0.4)
    assert seen_of(seen.wire()) == seen
    assert seen_of('{"name": "Маша", "aliases": [], "away": 1, "here": 2}').place is None, "сообщение прежнего робота"


def test_every_sign_has_its_words():
    for sign in later_sign.SIGNS:
        assert later_events.happened(f"*{sign}") == phrases.text(f"later.happened.{sign}")
