"""Дела до события (``later_events``, ADR-0182): «когда увидишь кошку, пришли фото», «когда отключу провод, поезжай в столовую», «когда
закончится песня, расскажи анекдот», «когда освободишься, спой»."""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_events, later_plans
from rob_box_dialog.later_events import FREE, LEFT, LEFT_S, MUSIC_OVER, PLUGGED, SETTLE_S, THINGS, UNPLUGGED
from rob_box_dialog.later_wait import AGAIN_S, HELD_S, WAIT_S, Seen
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import groups_for

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=3)))
CHAT = "telegram:7"
PHOTO = {"do": "act", "when": "когда увидишь кота", "what": "пришли фото", "promise": "пришлю фото"}
RIDE = {"do": "act", "when": "когда отключу провод", "what": "поезжай в столовую", "promise": "поеду в столовую"}
JOKE = {"do": "act", "when": "когда закончится песня", "what": "расскажи анекдот", "promise": "расскажу анекдот"}


class Robot:
    """Робот со списком дел: на проводе ли он и играет ли музыка - как скажут; часы идут по секунде."""

    def __init__(self, charging=None, playing=None, people=()):
        self.now, self.charging, self.playing = NOON.timestamp(), charging, playing
        self.book = lt.Later("", lambda: self.now, NOON.tzinfo, steady=lambda: self.now, charging=lambda: self.charging,
                             playing=lambda: self.playing, people=lambda: people)
        self.wait(1)

    def wait(self, seconds):
        """Прошло столько секунд; что за это время пришло пора сделать."""
        dues = []
        for _ in range(round(seconds)):
            self.now += 1
            dues += self.book.tick()
        return dues

    def ask(self, args, chat="", who="", heard=""):
        return self.book.call(args, chat, who, heard).said

    def sees(self, thing, away=1e6, here=0.0):
        return self.book.met(Seen(f"*{thing}", (), away, here))

    def plans(self, chat=""):
        return [plan.title for plan in lt.planned(self.book.items, self.book._time, chat)]


# -- чего ждать -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said, key, told", [
    ("когда увидишь кошку", "*cat", "когда увижу кошку"), ("когда увижу кота", "*cat", "когда увижу кота"),
    ("как увидишь пса", "*dog", "когда увижу пса"), ("когда прибежит собака", "*dog", "когда прибежит собака"),
    ("если увидишь мяч", "*sports ball", "если увижу мяч"), ("при виде собаки", "*dog", "при виде собаки"),
    ("если мимо пробежит кот", "*cat", "если мимо пробежит кот"),
    ("когда отключу провод", UNPLUGGED, "когда отключишь провод"), ("когда я сниму тебя с зарядки", UNPLUGGED, "когда снимешь меня с зарядки"),
    ("когда будешь без провода", UNPLUGGED, "когда буду без провода"), ("когда поставлю тебя на зарядку", PLUGGED, "когда поставишь меня на зарядку"),
    ("когда закончится песня", MUSIC_OVER, "когда закончится песня"), ("после этой песни", MUSIC_OVER, "после этой песни"),
    ("после того как закончится песня", MUSIC_OVER, "когда закончится песня"), ("когда допоёшь", MUSIC_OVER, "когда допою"),
    ("когда ты освободишься", FREE, "когда освобожусь"), ("когда закончится сказка", FREE, "когда закончится сказка"),
    ("когда все уйдут", LEFT, "когда все уйдут"), ("когда я уйду", LEFT, "когда уйдёшь"), ("когда Маша уедет", LEFT, "когда Маша уедет"),
    ("когда мы уйдём", LEFT, "когда вы уйдёте"), ("если никого не будет", LEFT, "если никого не будет"),
    ("когда останешься один", LEFT, "когда останусь один"), ("когда маша выйдет из комнаты", LEFT, "когда маша выйдет из комнаты"),
])
def test_what_is_waited_for(said, key, told):
    met = later_events.awaited(said, told=True)
    assert (met.who, met.said, met.again) == (key, told, False)


@pytest.mark.parametrize("said, who", [
    ("когда придёт Маша", "Маша"), ("когда придёт Мишка", "Мишка"), ("когда увидишь Барсика", "Барсика"), ("когда кто-нибудь придёт", "*"),
])
def test_a_person_is_still_a_person(said, who):
    assert later_events.awaited(said).who == who


@pytest.mark.parametrize("said", [
    "когда закипит чайник", "после обеда", "когда закончится совещание", "когда придёт сообщение на телефон", "если не увидишь кошку",
    "когда увидишь мои ключи", "через час", "", "когда", "когда уйдёшь", "когда уедешь в столовую", "когда уйдёт поезд", "когда выйдет новая серия",
    "когда Маша уснёт", "если никто не придёт",
])
def test_what_the_robot_would_not_notice(said):
    assert later_events.awaited(said) is None


@pytest.mark.parametrize("text, waits", [
    ("Робот, когда увидишь кошку, пришли фото", True), ("расскажи анекдот, когда закончится песня", True), ("после этой песни включи рок", True),
    ("когда отключу провод поезжай в столовую", True), ("когда зарядишься, поезжай в столовую", True), ("Робот, скажи, когда освободишься", True),
    ("Робот, когда закончится песня?", False), ("Робот, когда ты зарядишься?", False), ("Робот, ты видел кота?", False),
    ("Робот, когда все уйдут, выключи музыку", True), ("Робот, когда Маша уйдёт?", False), ("все ушли, выключи музыку", False),
    ("Робот, спой песню", False),
])
def test_the_request_opens_the_tool(text, waits):
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert (later_events.waits(text), kn.LATER_GROUP in groups_for(snapshot, text)) == (waits, waits)


@pytest.mark.parametrize("condition", [
    "когда придёт маша", "когда кто-нибудь придёт", "когда я вернусь", "когда увидишь кошку", "когда отключу провод", "когда закончится песня", "когда все уйдут"])
@pytest.mark.parametrize("request_said", [
    "пришли фото", "пришли мне её фото", "пришли мне сообщение", "пришли снимок в чат", "едь в столовую", "подъедь ко мне", "иди сюда", "дай знать", "убавь звук",
    "встреть его", "ответь ему", "жди меня", "пой", "помоги ему", "зажги огни", "скинь фото", "поезжай в столовую", "спой", "скажи"])
def test_the_request_is_seen_without_a_comma(condition, request_said):
    """Распознавание запятых не ставит: «когда увидишь кошку пришли фото» робот принимал за «они пришли», и тула не было вовсе."""
    text = f"{condition} {request_said}"
    assert later_events.waits(text) and later_events.awaited(text).said == later_events.awaited(condition).said
    assert later_events.without(text) == request_said


@pytest.mark.parametrize("text, said, rest", [
    ("когда гости пришли включи музыку", "когда гости пришли", "включи музыку"), ("когда увидишь книги скажи", "когда увижу книги", "скажи"),
    ("когда маша придёт с едой накрой на стол", "когда маша придёт с едой", "накрой на стол"),
])
def test_what_belongs_to_the_condition_stays_there(text, said, rest):
    assert (later_events.awaited(text).said, later_events.without(text)) == (said, rest)


@pytest.mark.parametrize("when, answer", [
    ("когда зарядишься", "Полон ли заряд, я не вижу"), ("когда закончится зарядка", "Полон ли заряд, я не вижу"),
    ("когда заряжусь", "Полон ли заряд, я не вижу"),
    ("когда сядет батарея", "О севшей батарее я скажу и сам"), ("когда разрядишься", "О севшей батарее я скажу и сам"),
    ("когда закипит чайник", "Такого я не замечу. Жду времени, человека, кошку"), ("когда телефон зарядится", "Такого я не замечу."),
    ("когда увидишь кошку или собаку", "Жду по одному"),
])
def test_the_battery_is_refused_with_a_reason(when, answer):
    """На проводе вольты - зарядного устройства, а не батареи: «зарядился» робот сказал бы сразу. Так же честно - об остальном."""
    robot = Robot()
    assert robot.ask({**JOKE, "when": when}).startswith(answer) and robot.book.items == []


# -- кошка в кадре ----------------------------------------------------------------------------------------------------


def test_the_cat_is_told_to_the_chat_and_the_photo_is_asked_for():
    robot = Robot()
    assert robot.ask(PHOTO, CHAT) == "Когда увижу кота, пришлю фото."
    assert robot.sees("dog") == () and robot.book.met(Seen("Маша", (), 1e6, 0.0)) == (), "ждали не их"
    (due,) = robot.sees("cat")
    assert (due.text, due.chat, due.met, due.here) == ("пришли фото", CHAT, "*cat", "Вижу кота.")
    turn = lt.due_turn(due)
    assert turn.met == "" and turn.later == kn.LATER_SEEN_NOTE.format(asked="в 12:00", by="", what="Вижу кота")
    assert robot.sees("cat") == () and robot.plans() == ["уже сделано в 12:00 — когда увижу кота, пришлю фото"]


def test_the_cat_is_not_somebody():
    """«Когда кто-нибудь придёт, скажи» - человек, а не кошка."""
    robot = Robot()
    robot.ask({"do": "remind", "when": "когда кто-нибудь придёт", "what": "сказать, что пришли"})
    robot.now += 60
    assert robot.sees("cat") == () and robot.book.met(Seen("", (), 1e6, 3.0))[0].say == "Здесь кто-то есть. Сообщаю, как просили."


def test_every_time_the_cat_comes():
    robot = Robot()
    told = robot.ask({**PHOTO, "when": "каждый раз, когда увидишь кота", "promise": "буду присылать фото"}, CHAT)
    assert told.startswith("Каждый раз, когда увижу кота, буду присылать фото. И так всю неделю.")
    assert len(robot.sees("cat")) == 1 and robot.sees("cat", away=AGAIN_S - 1) == ()
    robot.now += AGAIN_S + 60
    assert len(robot.sees("cat", away=AGAIN_S)) == 1


@pytest.mark.parametrize("args, heard, said", [
    ({"do": "remind", "when": "когда увидишь собаку", "what": "сказать, что пришла собака"}, "", "Вижу собаку. Сообщаю, как просили."),
    ({"do": "act", "when": "когда увидишь собаку", "what": "скажи мне", "promise": "скажу"}, "", "Вижу собаку. Сообщаю, как просили."),
    ({"do": "remind", "when": "когда увидишь мою сумку", "what": "напомнить взять её"}, "", "Вижу сумку. Напоминаю: взять её."),
])
def test_the_words_are_said_by_the_code(args, heard, said):
    robot = Robot()
    robot.ask(args, heard=heard)
    (due,) = robot.sees(later_events.awaited(args["when"]).who[1:])
    assert due.say == said


@pytest.mark.parametrize("what, tells", [
    ("я увидел кошку", True), ("твоя кошка у меня в кадре", True), ("сказать мне, что видишь кошку", True), ("покормить кошку", False), ("мяу", False),
])
def test_only_to_tell_about_the_cat(what, tells):
    """Модель пересказывает: «когда увидишь кошку, скажи мне» - «я увидел кошку» (2 из 4)."""
    robot = Robot()
    assert (robot.ask({"do": "remind", "when": "когда увидишь кошку", "what": what}) == "Когда увижу кошку, скажу тебе.") is tells


@pytest.mark.parametrize("promise", [
    "увижу собаку — полаю", "увижу собаку и полаю", "полаю, когда увижу собаку", "как увижу собаку — полаю", "каждый раз, когда увижу собаку, полаю",
    "полаю"])
def test_the_condition_is_said_once(promise):
    """«Когда увижу собаку, увижу собаку — полаю» (3 из 4)."""
    told = Robot().ask({"do": "act", "when": "когда увидишь собаку", "what": "полай", "promise": promise})
    assert told.partition(".")[0] in ("Когда увижу собаку, полаю", "Каждый раз, когда увижу собаку, полаю")


def test_the_words_of_the_person_are_truer():
    """На «когда поставлю тебя на зарядку, расскажи сказку» модель прислала «когда отключу провод» (1 из 4)."""
    robot = Robot()
    tale = {"do": "act", "when": "когда отключу провод", "what": "расскажи сказку", "promise": "расскажу сказку, когда меня поставят на зарядку"}
    assert robot.ask(tale, heard="когда поставлю тебя на зарядку, расскажи сказку") == "Когда поставишь меня на зарядку, расскажу сказку."
    ride = {**RIDE, "when": "когда кто-нибудь придёт"}
    assert robot.ask(ride, heard="если никого не будет, поезжай в столовую").startswith("Если никого не будет, поеду в столовую.")
    both = "когда увидишь кошку, полай, а когда отключу провод, расскажи сказку"
    assert robot.ask(tale, heard=both).startswith("Когда отключишь провод"), "условий два - о каком дело, сказала модель"


@pytest.mark.parametrize("when, heard, answer", [
    ("когда ты вернёшься", "когда я вернусь, напомни про цветы", "Когда вернёшься, напомню про цветы."),
    ("когда закипит чайник", "когда закипит чайник, напомни про цветы, а когда придёт Маша, спой", "Такого я не замечу."),
    ("через час", "через час напомни про цветы, а когда придёт Маша, спой", "Напомню через час про цветы."),
])
def test_the_condition_the_model_turned_over(when, heard, answer):
    """«Когда я вернусь» модель прислала словами робота - «когда ты вернёшься»: вышло бы «такого не замечу» (сухой стенд 28.12.2026)."""
    told = Robot(people=("Саша",)).ask({"do": "remind", "when": when, "what": "про цветы"}, who="Саша", heard=heard)
    assert told.startswith(answer)


def test_the_detector_knows_every_thing_by_name():
    for thing, names in THINGS.items():
        for name, seen in names.items():
            assert later_events.awaited(f"когда увидишь {seen}").who == f"*{thing}", name
            assert later_events.happened(f"*{thing}", f"когда увижу {seen}") == f"Вижу {seen}."


# -- провод и музыка --------------------------------------------------------------------------------------------------


def test_the_robot_rides_when_the_plug_is_out():
    robot = Robot(charging=True)
    assert robot.ask(RIDE) == "Когда отключишь провод, поеду в столовую. Замечу не сразу: по батарее это видно через минуту."
    assert robot.wait(100) == []
    robot.charging = False
    assert robot.wait(SETTLE_S) == [], "вольтметр дрожит"
    (due,) = robot.wait(1)
    assert (due.text, due.say, due.here) == ("поезжай в столовую", "", "Провод отключили.")
    assert "Провод отключили" in lt.due_turn(due).later and robot.wait(100) == []


def test_there_is_no_plug_to_wait_for():
    robot = Robot(charging=False)
    assert robot.ask(RIDE) == "Провода сейчас и так нет. Скажи — сделаю сразу." and robot.book.items == []
    robot.charging = True
    assert robot.ask({**JOKE, "when": "когда поставлю тебя на зарядку"}) == "Я и так на зарядке. Скажи — сделаю сразу."
    robot.charging = None
    assert robot.ask(RIDE).startswith("Когда отключишь провод"), "батарея ещё молчит - ждём"


def test_the_node_that_woke_up_is_not_a_change():
    robot = Robot()
    robot.ask(RIDE)
    robot.charging = False
    assert robot.wait(30) == [], "вольты пришли впервые, а провода не трогали"


def test_a_pause_between_the_songs_is_not_the_end():
    robot = Robot(playing=True)
    assert robot.ask(JOKE) == "Когда закончится песня, расскажу анекдот."
    robot.playing = False
    robot.wait(2)
    robot.playing = True
    assert robot.wait(30) == []
    robot.playing = False
    (due,) = robot.wait(10)
    assert (due.text, due.here) == ("расскажи анекдот", "Музыка закончилась.")


def test_the_song_of_yesterday_is_not_this_one():
    """Без дел в списке музыку тоже смотрят: иначе её вчерашний конец увидели бы, как только попросят."""
    robot = Robot(playing=True)
    robot.playing = False
    robot.wait(30)
    robot.ask({**JOKE, "when": "после этой песни"})
    assert robot.wait(30) == []
    robot.playing = True
    robot.wait(30)
    robot.playing = False
    assert len(robot.wait(10)) == 1


def test_a_reminder_when_the_plug_is_out():
    robot = Robot(charging=True)
    told = robot.ask({"do": "remind", "when": "когда отключу провод", "what": "взять ключи"}, who="Саша")
    assert told.startswith("Когда отключишь провод, напомню тебе: взять ключи.")
    robot.charging = False
    assert [due.say for due in robot.wait(10)] == ["Провод отключили. Саша, напоминаю: взять ключи."]


# -- когда все уйдут --------------------------------------------------------------------------------------------------


MUTE = {"do": "act", "when": "когда все уйдут", "what": "выключи музыку", "promise": "выключу музыку"}


def alone(robot, seconds):
    """Диалог говорит: столько секунд рядом никого."""
    return robot.book.met(Seen(LEFT, here=seconds))


def test_the_music_stops_when_everybody_has_left():
    robot = Robot()
    assert robot.ask(MUTE) == "Когда все уйдут, выключу музыку. Пойму это, когда десять минут никого не увижу и не услышу."
    robot.now += LEFT_S + 5
    assert alone(robot, LEFT_S - 1) == () and robot.book.met(Seen("Маша", (), 1e6, 0.0)) == ()
    (due,) = alone(robot, LEFT_S)
    assert (due.text, due.met, due.here) == ("выключи музыку", LEFT, "Рядом никого.") and alone(robot, LEFT_S + 30) == ()


def test_the_chat_asks_when_the_room_is_already_empty():
    """Срок - с просьбы: рядом никого уже час, но сделать это тут же - не то, о чём просили."""
    robot = Robot()
    robot.ask(MUTE, CHAT)
    robot.now += 60
    assert alone(robot, 3600) == ()
    robot.now += LEFT_S
    assert [due.chat for due in alone(robot, 3600 + LEFT_S)] == [CHAT]


def test_every_time_they_leave():
    robot = Robot()
    robot.ask({**MUTE, "when": "каждый раз, когда все уходят", "promise": "буду выключать музыку"})
    robot.now += LEFT_S
    assert len(alone(robot, LEFT_S)) == 1
    robot.now += 60
    assert alone(robot, LEFT_S + 60) == (), "они и не возвращались"
    robot.now += 2 * LEFT_S
    assert len(alone(robot, LEFT_S)) == 1


# -- когда освободишься -----------------------------------------------------------------------------------------------


def test_the_free_robot_is_known_to_the_dialogue():
    """Свободен ли робот, знает диалог: дело уходит ему сразу, а ждёт он (``later_turns``)."""
    robot = Robot()
    assert robot.ask({**JOKE, "when": "когда освободишься"}) == "Когда освобожусь, расскажу анекдот."
    (due,) = robot.wait(1)
    assert (due.met, due.here, due.text) == (FREE, "Освободился.", "расскажи анекдот") and robot.wait(5) == []


# -- поездка подошла, а робот на проводе ------------------------------------------------------------------------------


def test_the_ride_waits_for_the_plug():
    """Раньше: «Отключи провод и скажи ещё раз» - и провод отключали, а робот стоял."""
    robot = Robot(charging=True)
    robot.ask({**RIDE, "when": "через минуту"})
    (due,) = robot.wait(60)
    assert due.say == "Мне пора ехать, а я на зарядке. Отключи провод — поеду."
    assert robot.plans() == ["когда отключишь провод, поеду в столовую"]
    robot.charging = False
    assert [(one.text, one.say) for one in robot.wait(10)] == [("поезжай в столовую", "")]


def test_the_ride_does_not_wait_for_the_plug_all_day():
    robot = Robot(charging=True)
    robot.ask({**RIDE, "when": "через минуту"})
    robot.ask({**RIDE, "when": "через минуту"}, CHAT)
    robot.wait(60)
    (due,) = robot.wait(HELD_S)
    assert (due.chat, due.say) == (CHAT, "Провод так и не отключили — я никуда не поехал.")
    robot.charging = False
    assert robot.wait(30) == [], "через полчаса он уже никуда не тронется"


def test_the_ride_with_the_one_who_came_waits_too():
    robot = Robot(charging=True, people=("Маша",))
    robot.ask({**RIDE, "when": "когда придёт Маша"})
    (due,) = robot.book.met(Seen("Маша", (), 1e6, 0.0))
    assert due.say == "Мне пора ехать, а я на зарядке. Отключи провод — поеду."
    robot.charging = False
    assert [one.text for one in robot.wait(10)] == ["поезжай в столовую"]


# -- перечислить и снять ----------------------------------------------------------------------------------------------


def test_the_deed_is_listed_and_cancelled_by_its_words():
    robot = Robot(charging=True)
    robot.ask(PHOTO)
    robot.ask(RIDE)
    assert robot.ask({"do": "list"}) == "Когда увижу кота, пришлю фото. Когда отключишь провод, поеду в столовую."
    assert robot.ask({"do": "cancel", "when": "когда увидишь кота"}, heard="когда увидишь кота, фото не присылай") == (
        "Отменил обещание: когда увижу кота, пришлю фото.")
    assert robot.plans() == ["когда отключишь провод, поеду в столовую"]


def test_the_week_is_over():
    robot = Robot()
    robot.ask(PHOTO, CHAT)
    robot.now += WAIT_S
    (due,) = robot.book.tick()
    assert (due.chat, due.say) == (CHAT, "Неделю ждал и не дождался: когда увижу кота, пришлю фото.")


@pytest.mark.parametrize("text, owed", [
    ("Робот, когда увидишь кошку, пришли фото", kn.VIOLATION_LATER_FORGOTTEN), ("Робот, когда закончится песня, расскажи анекдот", kn.VIOLATION_LATER_FORGOTTEN),
    ("если батарея сядет, что ты сделаешь?", ""), ("Робот, ты видел кота?", ""),
])
def test_a_promise_without_the_tool_is_not_enough(text, owed):
    from rob_box_dialog.command import parse

    assert later_plans.owed(text, parse({"speech": "Хорошо."})) == owed
