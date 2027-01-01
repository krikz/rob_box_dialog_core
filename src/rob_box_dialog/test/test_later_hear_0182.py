"""Дела до звука (``later_hear``, ADR-0182): «когда залает собака, скажи», «если заплачет малыш, напиши мне»."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_events, later_hear, phrases
from rob_box_dialog.later_wait import AGAIN_S, Seen
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import groups_for

NOON = datetime(2027, 1, 2, 12, 0, tzinfo=timezone(timedelta(hours=3)))
CHAT = "telegram:7"


class Robot:
    """Робот со списком дел. ``hears`` - есть ли у него ухо."""

    def __init__(self, hears=True):
        self.now = NOON.timestamp()
        self.book = lt.Later("", lambda: self.now, NOON.tzinfo, steady=lambda: self.now, hears=lambda: hears)

    def ask(self, when, what="сказать", do="remind", promise="", chat="", heard=""):
        return self.book.call({"do": do, "when": when, "what": what, "promise": promise}, chat, "", heard).said

    def hears(self, sound, away=1e6, here=0.0):
        return self.book.met(Seen(f"*{sound}", (), away, here))


@pytest.mark.parametrize(
    "said, sound, told",
    [
        ("когда залает собака", "bark", "когда залает собака"),
        ("когда услышишь лай", "bark", "когда услышу лай"),
        ("если собака начнёт лаять", "bark", "если собака начнёт лаять"),
        ("когда замяукает кошка", "meow", "когда замяукает кошка"),
        ("если заплачет ребёнок", "cry", "если заплачет ребёнок"),
        ("если малыш заревёт", "cry", "если малыш заревёт"),
        ("когда услышишь, что плачет малыш", "cry", "когда услышу что плачет малыш"),
        ("если кто-то кричит", "scream", "если кто-то кричит"),
        ("когда постучат", "knock", "когда постучат"),
        ("если кто-нибудь постучит в дверь", "knock", "если кто-нибудь постучит в дверь"),
        ("когда позвонят в дверь", "doorbell", "когда позвонят в дверь"),
        ("когда услышишь звонок", "doorbell", "когда услышу звонок"),
        ("как услышишь звонок", "doorbell", "когда услышу звонок"),
        ("когда услышишь телефонный звонок", "phone", "когда услышу телефонный звонок"),
        ("когда услышишь звонок будильника", "alarm", "когда услышу звонок будильника"),
        ("как залает собака", "bark", "когда залает собака"),
        ("как собака залает", "bark", "когда собака залает"),
        ("как постучат", "knock", "когда постучат"),
        ("как я захраплю", "snore", "когда захрапишь"),
        ("когда зазвонит телефон", "phone", "когда зазвонит телефон"),
        ("когда сработает датчик дыма", "alarm", "когда сработает датчик дыма"),
        ("если услышишь писк", "alarm", "если услышу писк"),
        ("когда завоет сирена", "siren", "когда завоет сирена"),
        ("если потечёт вода", "water", "если потечёт вода"),
        ("когда услышишь воду", "water", "когда услышу воду"),
        ("когда я захраплю", "snore", "когда захрапишь"),
        ("когда закашляет дедушка", "cough", "когда закашляет дедушка"),
        ("когда включу пылесос", "vacuum", "когда включишь пылесос"),
        ("когда хлопну в ладоши", "clap", "когда хлопнешь в ладоши"),
        ("когда начнётся салют", "firework", "когда начнётся салют"),
        ("если что-нибудь разобьётся", "glass", "если что-нибудь разобьётся"),
        ("когда услышишь звон стекла", "glass", "когда услышу звон стекла"),
    ],
)
def test_what_sound_is_waited_for(said, sound, told):
    met = later_events.awaited(said, told=True)
    assert (met.who, met.said, met.again) == (f"*{sound}", told, False)
    assert later_hear.is_sound(met.who) and later_events.of_dialogue(met.who) and not later_events.is_thing(met.who)


@pytest.mark.parametrize(
    "said",
    [
        "когда перестанет лаять",
        "когда закипит вода",
        "когда закончится вода",
        "когда хлопнет дверь",
        "когда услышишь песню",
        "когда мне позвонят",
        "когда заплачу за интернет",
        "если не услышишь лай",
        "как лает собака",
        "как залаяла собака",
        "как постучать в дверь",
        "как работает звонок",
        "когда телефон зарядится",
    ],
)
def test_what_is_not_a_sound_the_robot_waits_for(said):
    assert later_events.awaited(said, told=True) is None


@pytest.mark.parametrize(
    "said, who",
    [
        ("когда увидишь кошку", "*cat"),
        ("когда увидишь телефон", "*cell phone"),
        ("когда закончится песня", "*music_over"),
        ("когда я скажу вечеринка", "*said вечеринка"),
        ("когда услышишь слово стук", "*said стук"),
        ("когда придёт Маша", "Маша"),
    ],
)
def test_what_was_waited_for_before_is_as_it_was(said, who):
    assert later_events.awaited(said, told=True).who == who


@pytest.mark.parametrize(
    "text, rest",
    [
        ("когда залает собака скажи мне", "скажи мне"),
        ("позови меня когда постучат в дверь", "позови меня"),
        ("когда я захраплю разбуди меня", "разбуди меня"),
        ("когда хлопну в ладоши включи музыку", "включи музыку"),
        ("если услышишь, что плачет ребёнок, напиши мне", "напиши мне"),
        ("услышу стук — скажу", "скажу"),
        ("услышу, что плачет малыш, - напишу тебе", "напишу тебе"),
        ("когда услышишь стук в дверь пришли фото", "пришли фото"),
    ],
)
def test_the_request_without_the_condition(text, rest):
    assert later_events.without(text) == rest


@pytest.mark.parametrize(
    "text, waits",
    [
        ("Робот, когда залает собака, скажи мне", True),
        ("робот если заплачет малыш напиши мне", True),
        ("Робот, когда залает собака?", False),
        ("Робот, кто стучит?", False),
        ("Робот, ты слышишь лай?", False),
    ],
)
def test_the_request_opens_the_tool(text, waits):
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert (later_events.waits(text), kn.LATER_GROUP in groups_for(snapshot, text)) == (waits, waits)


def test_the_bark_is_told_to_the_chat():
    robot = Robot()
    assert robot.ask("когда залает собака", chat=CHAT) == "Когда залает собака, напишу сюда."
    assert robot.hears("meow") == (), "ждали не её"
    (due,) = robot.hears("bark")
    assert (due.say, due.chat) == ("Слышу лай. Сообщаю, как просили.", CHAT)
    assert robot.hears("bark") == ()


@pytest.mark.parametrize(
    "when, what",
    [
        ("когда залает собака", "что залаяла собака"),
        ("если заплачет малыш", "что малыш заплакал"),
        ("когда постучат", "постучали в дверь"),
        ("если что-нибудь разобьётся", "что-то разбилось"),
        ("если потечёт вода", "что полилась вода"),
        ("когда кто-нибудь закричит", "кто-то закричал"),
    ],
)
def test_the_model_retells_the_sound_in_the_past(when, what):
    """Живая модель шлёт «что залаяла собака» (сухой стенд 01.01.2027): это всё ещё «скажи», а не напоминание."""
    assert Robot().ask(when, what).endswith(", скажу тебе.")


def test_only_told_that_somebody_knocks():
    robot = Robot()
    assert robot.ask("когда постучат", "сказать, что стучат в дверь") == "Когда постучат, скажу тебе."
    assert robot.hears("knock")[0].say == "Кажется, стучат. Сообщаю, как просили."


def test_a_deed_is_done_by_the_model():
    robot = Robot()
    assert (
        robot.ask("когда хлопну в ладоши", "включи музыку", "act", "включу музыку")
        == "Когда хлопнешь в ладоши, включу музыку."
    )
    (due,) = robot.hears("clap")
    assert (due.text, due.here) == ("включи музыку", "Слышу хлопки.")
    assert lt.due_turn(due).later == kn.LATER_HAPPENED_NOTE.format(asked="в 12:00", by="", what="Слышу хлопки")


def test_the_sound_that_was_before_the_request_does_not_count():
    """Собака лаяла и до просьбы: «когда залает» - о следующем разе."""
    robot = Robot()
    robot.now += 100
    robot.ask("когда залает собака")
    robot.now += 5
    assert robot.hears("bark", here=20.0) == ()
    robot.now += 60
    assert len(robot.hears("bark", away=35.0)) == 1


def test_every_time_but_not_for_every_bark():
    robot = Robot()
    assert robot.ask("каждый раз, когда залает собака").startswith("Каждый раз, когда залает собака, скажу тебе.")
    assert len(robot.hears("bark")) == 1
    robot.now += 60
    assert robot.hears("bark", away=40.0) == ()
    robot.now += AGAIN_S
    assert len(robot.hears("bark", away=AGAIN_S)) == 1


def test_the_same_bark_told_again_is_not_the_next_one():
    """О лае диалог говорит ещё минуту, раз в четыре секунды, а сообщение идёт не мгновенно: это не второй лай."""
    robot = Robot()
    robot.ask("каждый раз, когда залает собака")
    robot.now += 1000.02
    assert len(robot.hears("bark", away=1000.0, here=0.0)) == 1
    robot.now += 4.18
    assert robot.hears("bark", away=1000.0, here=4.1) == ()


def test_a_robot_without_an_ear_says_so():
    robot = Robot(hears=False)
    assert robot.ask("когда залает собака") == "Звуков я сейчас не различаю, только речь. Скажи мне сам — сделаю."
    assert robot.book.items == []
    assert robot.ask("когда увидишь кошку") == "Когда увижу кошку, скажу тебе."


def test_two_sounds_at_once():
    assert Robot().ask("когда постучат или позвонят в дверь") == "Жду по одному: скажи про каждого отдельно."


def test_every_sound_has_its_words():
    for sound in later_hear.SOUNDS:
        said = later_events.happened(f"*{sound}")
        assert said.endswith(".") and phrases.text(f"later.happened.{sound}") == said
