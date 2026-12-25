"""«Дальше вживую», «верни готовые», «чередуй» исполняет код, без модели (rob_box_project#6949).

Шифу 24.12.2026: «сейчас все делаем вживую но надо прикинуть кейсы когда мы заходим миксовать одно с другим». Режим
человек называет сам, хост читает его из реплики (``rob_box_music.render_mode.render_route``) и отдаёт путь
``render:<режим>``. Модели выбирать нечего: на «дальше вживую» она завела бы второй сет.
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.code_order import asks_more, code_order
from rob_box_dialog.command import Command, form_schema
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult, audible
from rob_box_dialog.session import MusicStateRef, Session, SessionSnapshot
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, command_form, form_tools

ROUTES = tuple(f"{kn.RENDER_ROUTE}:{mode}" for mode in ("live", "ready", "mix"))
SAID = "Дальше играю вживую."
PHRASES = ("дальше вживую", "верни готовые", "чередуй живые и готовые", "робот сегодня всё играем вживую")
NEW_MUSIC = ("generate_music", "request_music", "dj_set")


def _snap(agent: str = "personality", owners=OWNERS) -> SessionSnapshot:
    return SessionSnapshot(agent=agent, session_id="t", epoch=0, started_at=0.0, owners=owners)


def _form(text: str, sing: str = ROUTES[0]):
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


# --- семья пути и её форма ---


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("over_music", [False, True])
def test_the_mode_of_the_music_is_its_own_family(route, over_music):
    for text in (*PHRASES, "хватит битбокса, дальше вживую"):  # слово другой семьи путь хоста не перебивает
        assert kn.sing_family(route, over_music, text) == "render"


def test_the_form_has_neither_new_music_nor_a_performance():
    """Мутация: оставить модели ``dj_set`` - «дальше вживую» завело бы второй сет поверх первого."""
    form = _form("дальше вживую")
    assert form.sing_form.needs_tool == kn.EDIT_TOOL and form.sing_form.perform_closed
    assert set(form.closed_tools()) >= set(NEW_MUSIC)
    assert "perform" not in form_schema(kn.command_schema("json"), form)["properties"]
    offered = [tool.name for tool in form_tools([get_tool(name) for name in NEW_MUSIC], form, "personality", OWNERS)]
    assert offered == [kn.EDIT_TOOL]


# --- заказ кодом ---


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("text", PHRASES)
def test_the_order_has_no_arguments(route, text):
    """Слова хода тулу подставляет хост (``heard_text``): поля для них у ``edit_music`` нет, лишний аргумент он бы
    отверг."""
    order = code_order(_form(text, route), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [(kn.EDIT_TOOL, {})]
    assert order.speech is None and order.perform is None


def test_a_verb_of_motion_is_not_a_second_request():
    """«Вернись к готовым» разбор второй просьбы читает поездкой. Хост отдаёт путь, только когда разобрал реплику
    целиком, поэтому заказ собирает код. Песне и пьесе проверка нужна: «спой хором калинку и поезжай на кухню»."""
    text = "вернись к готовым"
    assert asks_more(text)
    assert code_order(_form(text), _snap()) is not None
    assert code_order(_form(f"сыграй калинку и {text}", f"{kn.PLAY_ROUTE}:named"), _snap()) is None


def test_the_order_needs_the_tool_of_the_agent():
    assert code_order(_form("дальше вживую"), _snap(agent=kn.TEXT_CHANNEL_AGENT)) is not None  # просят и из чата
    silent = tuple(owner for owner in OWNERS if owner != "music")
    assert len(silent) < len(OWNERS)
    assert code_order(_form("дальше вживую"), _snap(owners=silent)) is None


# --- идёт ли сет ---


def test_a_set_is_the_frame_of_the_dj_or_the_mark_of_the_player():
    session = Session("personality", owners=OWNERS)
    assert not session.snapshot.set_playing
    session.set_music(MusicStateRef("playing", title="Калинка"))  # отдельный трек - не сет
    assert session.snapshot.music_playing and not session.snapshot.set_playing
    session.push_scene("DJ", "code")
    assert session.snapshot.set_playing
    chat = Session(kn.TEXT_CHANNEL_AGENT, owners=OWNERS)  # кадра у чата нет, сет видно по плееру
    chat.set_music(MusicStateRef("playing", title="Космос", dj=True))
    assert chat.snapshot.set_playing and chat.snapshot.top("DJ") is None
    chat.set_music(MusicStateRef())
    assert not chat.snapshot.set_playing


# --- ход целиком ---


class _Ports:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([tool.name for tool in tools])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [(call.tool, dict(call.args)) for call in actions]
        return [
            ActionResult(f"{turn_id}/{at}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                         "done", None, {"heard": False, "message": SAID})
            for at, call in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return "sp"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return {"status": "pending"}


class _Host:
    """Хост пути хода, который спрашивает, идёт ли сет."""

    def __init__(self, route=""):
        self.route, self.asked = route, []

    def __call__(self, text, recent, playing, voiced=False, in_set=False):
        self.asked.append((playing, in_set))
        return self.route


def _turn(ports, host, text, session=None):
    session = session or Session("personality", owners=OWNERS)
    engine = TurnEngine(session, ports, system_prompt="Ты робот.", sing=host)
    return asyncio.run(engine.run(Addressed(text, VOICE)))


@pytest.mark.parametrize("route", ROUTES)
def test_the_turn_goes_without_the_model_and_says_the_phrase_of_the_code(route):
    ports = _Ports()
    done = _turn(ports, _Host(route), "робот дальше вживую")
    assert ports.asked == []
    assert ports.executed == [(kn.EDIT_TOOL, {})]
    assert ports.said == [SAID]
    assert (done.stage, done.status, done.llm_calls, done.reason) == ("done", "finished", 0, "code_order")


def test_the_phrase_is_said_during_a_performance_too():
    """Способ меняется со следующего трека, сразу его не слышно: ``heard`` в исходе - ``False``, фраза не молчит."""
    done = ActionResult("t1/0", 0, "personality", kn.EDIT_TOOL, kn.TOOL_CLASSES[kn.EDIT_TOOL], "done", None,
                        {"heard": False, "message": SAID})
    assert audible([done], speaks=False, performing=True) == [done]


def test_the_host_knows_if_a_set_is_playing():
    """Мутация: не передать ``in_set`` - «играй вживую» под сетом осталось бы заказом одного трека."""
    host, session = _Host(), Session("personality", owners=OWNERS)
    ports = _Ports([Answer(Command(speech="Ладно.")) for _ in range(3)])
    _turn(ports, host, "робот играй вживую", session)
    session.set_music(MusicStateRef("playing", title="Калинка"))
    _turn(ports, host, "робот играй вживую", session)
    session.set_music(MusicStateRef("playing", title="Космос", dj=True))
    _turn(ports, host, "робот играй вживую", session)
    assert host.asked == [(False, False), (True, False), (True, True)]


def test_a_host_without_the_question_works_as_before():
    ports = _Ports([Answer(Command(speech="Ладно."))])
    done = _turn(ports, lambda text, recent, playing: "", "робот играй вживую")
    assert len(ports.asked) == 1 and done.status == "finished"
    assert ports.said == ["Ладно."]
