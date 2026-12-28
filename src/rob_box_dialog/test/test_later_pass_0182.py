"""«Передай Маше, что ужин готов» (``later_pass``, ADR-0182): без «когда придёт» - а это дело до встречи с ней.

Срез открывал на такие слова один поиск знакомого: робот предлагал ехать искать.
"""

from datetime import datetime, timedelta, timezone

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later as lt
from rob_box_dialog import later_meet, later_pass, later_plans
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import parse
from rob_box_dialog.later_wait import Seen
from rob_box_dialog.person_names import same_person, seen
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import groups_for
from stop_stand import words  # noqa: E402 - стенд рядом
from test_later_turn_0182 import Planner, robot, run  # noqa: E402

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=timezone(timedelta(hours=3)))
DINNER = "робот передай маше что ужин в холодильнике"


class Desk:
    """Список дел робота, который знает в лицо Марию и Степаныча; часы стоят."""

    def __init__(self):
        self.now = NOON.timestamp()
        self.book = lt.Later("", lambda: self.now, NOON.tzinfo, steady=lambda: self.now, people=lambda: ("Мария", "Степан Степанович"))

    def ask(self, heard, when="", what="", do="remind", who="Саша"):
        return self.book.call({"do": do, "when": when, "what": what}, "", who, heard).said

    def comes(self, name):
        return [due.say or due.text for due in self.book.met(Seen(name, away=1e6))]


# -- кому и что -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, whom, words, waited", [
    (DINNER, "маше", "ужин в холодильнике", "когда увидишь Машу"),
    ("Робот, передай Маше, что ужин в холодильнике.", "Маше", "ужин в холодильнике", "когда увидишь Машу"),
    ("передай привет Степанычу", "Степанычу", "привет", "когда увидишь Степаныча"),
    ("передай маше привет", "маше", "привет", "когда увидишь Машу"),
    ("передай большой привет дяде марио", "дяде марио", "большой привет", "когда увидишь дядю Марио"),
    ("передай пожалуйста петру сергеевичу что приходил курьер", "петру сергеевичу", "приходил курьер", "когда увидишь Петра Сергеевича"),
    ("передай Шифу, чтобы позвонил", "Шифу", "чтобы позвонил", "когда увидишь Шифу"),
    ("передай маме ужин готов", "маме", "ужин готов", "когда увидишь маму"),
    ("сообщи начальнику что всё в порядке", "начальнику", "всё в порядке", "когда увидишь начальника"),
    ("передай завтра степанычу что совещание в три", "степанычу", "совещание в три", "когда увидишь Степаныча"),
    ("напомни маше позвонить врачу", "маше", "позвонить врачу", "когда увидишь Машу"),
    ("передай ребятам что я уехал", "ребятам", "я уехал", "когда кто-нибудь придёт"),
])
def test_whom_and_what(text, whom, words, waited):
    assert later_pass.passed(text) == (whom, words) and later_pass.condition(text) == waited
    snapshot = Session(kn.AGENTS[0], clock=lambda: 0.0, session_id="t").snapshot
    assert kn.LATER_GROUP in groups_for(snapshot, text)


@pytest.mark.parametrize("text", [
    "напомни мне позвонить врачу", "напомни через час выключить духовку", "передай ей что я ушёл", "передай всем что обед готов", "передай мне пульт",
    "передай пульт маше", "передай управление", "передай в чат что всё хорошо", "передай это личности", "сообщи когда закончишь", "сообщи погоду",
    "скажи маше привет", "что передали маше", "", "передай",
])
def test_not_words_for_another(text):
    assert not later_pass.whom(text) and not later_pass.condition(text)


@pytest.mark.parametrize("whom, him", [
    ("маше", "Машу"), ("оле", "Олю"), ("марии", "Марию"), ("игорю", "Игоря"), ("андрею", "Андрея"), ("льву", "Льва"), ("павлу", "Павла"),
    ("никите", "Никиту"), ("илье", "Илью"), ("Петру Сергеевичу", "Петра Сергеевича"), ("марии ивановне", "Марию Ивановну"),
    ("дяде марио", "дядю Марио"), ("тёте Оле", "тётю Олю"), ("товарищу Шифу", "товарища Шифу"), ("Седому усачу", "Седого усача"), ("гостю", "гостя"),
])
def test_to_whom_and_whom(whom, him):
    assert seen(whom) == him


def test_a_name_unlike_a_known_one_is_another_person():
    """«Марио» и «Мария» расходятся одним окончанием - слова сантехнику услышала бы она."""
    assert not same_person("дядю Марио", "Мария") and same_person("дядю Марио", "Марио")


# -- поставить --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("when", ["", "когда увидишь Машу", "при встрече", "когда увидишь её", "сейчас"])
def test_the_words_wait_for_the_person(when):
    """Чего ждать, модель может и не сказать: на «на какое время?» человеку ответить нечего."""
    desk = Desk()
    assert desk.ask(DINNER, when, "ужин в холодильнике") == "Когда увижу Машу, передам: ужин в холодильнике."
    assert desk.comes("Степан Степанович") == [] and desk.comes("Мария") == ["Мария, Саша просит передать: ужин в холодильнике."]


@pytest.mark.parametrize("heard, when, what, answer", [
    ("передай завтра степанычу что совещание в три", "завтра", "совещание в три", "Завтра, когда увижу Степаныча, передам: совещание в три."),
    ("передай через час степанычу что совещание в три", "через час", "совещание в три", "Напомню через час: совещание в три."),
    ("напомни маше позвонить врачу", "", "позвонить врачу", "Когда увижу Машу, напомню: позвонить врачу."),
    ("передай ребятам что я уехал", "", "я уехал", "Когда кто-нибудь придёт, передам: я уехал."),
    ("передай привет Игорю", "", "привет",
     "Когда увижу Игоря, передам привет. Только в лицо я этого человека пока не знаю: пусть подойдёт и назовётся."),
    ("напомни мне позвонить врачу", "", "позвонить врачу", "Не понял, на какое время. Скажи, когда, — запомню."),
])
def test_a_named_time_is_stronger(heard, when, what, answer):
    assert Desk().ask(heard, when, what) == answer


def test_from_whom_is_asked():
    assert Desk().ask("передай маше что я задержусь", what="я задержусь", who="") == "От кого передать? Назови имя."


# -- модель только обещает --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, answer, owed", [
    (DINNER, {"speech": "Хорошо, передам."}, True), (DINNER, {"speech": "Маша, ужин в холодильнике!"}, False),
    (DINNER, {"speech": "Передам!", "actions": [{"tool": kn.LATER_TOOL, "args": {"do": "remind"}}]}, False),
    ("робот передай маше привет", {"speech": "Ищу Машу, передам.", "actions": [{"tool": kn.FIND_TOOL, "args": {"name": "Маша"}}]}, False),
    (DINNER, {"speech": "Хорошо, передам Маше, как только она появится.", "actions": [{"tool": "memory_save", "args": {"fact": "ужин в холодильнике"}}]}, True),
    ("робот передай всем что обед готов", {"speech": "Передам."}, False),
])
def test_a_promise_without_the_tool_is_owed(text, answer, owed):
    assert later_plans.owed(text, parse(answer)) == (kn.VIOLATION_LATER_FORGOTTEN if owed else "")


def test_the_code_writes_it_down():
    """И со второго раза одними словами - ставит код; срок, которого он не разобрал, на совести модели."""
    args = later_plans.by_code(kn.VIOLATION_LATER_FORGOTTEN, DINNER)
    assert args == {"do": "remind", "when": "когда увидишь Машу", "what": "ужин в холодильнике"}
    assert later_meet.meeting(args["when"]).who == "Машу"
    assert later_plans.by_code(kn.VIOLATION_LATER_FORGOTTEN, "через час передай маше что ужин в холодильнике") == {}


# -- ход: ставит код --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("request_, when, what", [
    ("передай маше что ужин в холодильнике", "когда увидишь Машу", "ужин в холодильнике"), ("передай привет петру сергеевичу", "когда увидишь Петра Сергеевича", "привет"),
    ("сообщи денчику что совещание в три", "когда увидишь Денчика", "совещание в три"), ("передай Маше: купи хлеба и молока", "когда увидишь Машу", "купи хлеба и молока"),
    ("слушай, не мог бы ты передать Саше, что я ушёл?", "когда увидишь Сашу", "я ушёл"), ("передай кому-нибудь что я ушёл", "когда кто-нибудь придёт", "я ушёл"),
    ("передай большое спасибо дяде марио", "когда увидишь дядю Марио", "большое спасибо"), ("передай маше пусть зайдёт и позвонит", "когда увидишь Машу", "пусть зайдёт и позвонит"),
])
def test_the_whole_request_is_in_the_words(request_, when, what):
    assert later_pass.order(request_) == {"do": "remind", "when": when, "what": what}


@pytest.mark.parametrize("request_", [
    "передай маше что ужин готов и включи музыку", "передай Маше привет. Включи музыку", "передай завтра степанычу что совещание в три", "через час передай маше что ужин готов",
    "расскажи сказку и передай маше что я ушёл", "как передать маше файл", "передай маше", "передай маше и пете что ужин готов", "передай маше завтра что совещание",
    "передай ей что я ушёл", "найди машу и передай ей что ужин готов", "",
])
def test_the_rest_is_for_the_model(request_):
    assert later_pass.order(request_) == {}


def asks(ports, text, source=VOICE, **more):
    run(ports, Addressed(text, source, **more), session=robot())
    return [text for kind, text in ports.log if kind == "say"]


def test_the_code_puts_it_without_the_model():
    """Живая модель говорила слова в пустоту, переспрашивала, где Маша, или обещала и не записывала (8 ответов из 16)."""
    ports = Planner([])
    assert asks(ports, "Робот, передай Маше, что ужин в холодильнике") == ["Когда увижу Машу, передам: ужин в холодильнике."] and ports.asked == []


def test_at_the_meeting_it_is_not_put_off_again():
    """«Когда придёт Маша…» дождались, просьба - «передай Маше, что ужин готов»: говорит модель, а не откладывает код."""
    ports = Planner([words("Маша, ужин готов!")])
    assert asks(ports, "передай Маше, что ужин готов", kn.LATER_SOURCE, later=" [пора]", met="Маша") == ["Маша, ужин готов!"] and ports.book.items == []


@pytest.mark.parametrize("words_, told", [
    ("привет", "передам привет"), ("большое спасибо", "передам большое спасибо"), ("чтобы купила хлеба", "передам, чтобы купила хлеба"), ("ужин готов", "передам: ужин готов"),
])
def test_how_it_sounds(words_, told):
    desk = Desk()
    assert desk.ask(f"передай маше {words_}", what=words_) == f"Когда увижу Машу, {told}."
    assert desk.comes("Мария") == [f"Мария, Саша просит {told.replace('передам', 'передать')}."]
