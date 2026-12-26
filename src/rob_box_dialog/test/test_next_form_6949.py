"""«Следующий трек» под сетом исполняет код, без модели (rob_box_project#6949).

Живой ход 26.12.2026: «Робот, следующий трек» — модель прочла снимок плеера, сказала «Следующий по плану — «Control».
Переключаюсь.» и не позвала ничего. Просьбу целиком читает хост (``rob_box_music.next_track.next_route``), путь —
``next:track``; исполняет ``edit_music``, а говорит фраза исхода.
"""

import asyncio

import pytest

from rob_box_core.tool_catalog import get_tool
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.code_order import code_order
from rob_box_dialog.command import form_schema
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import MusicStateRef, Session, SessionSnapshot
from rob_box_dialog.turn import TurnEngine, _Turn, command_form, form_tools

ROUTE = f"{kn.NEXT_ROUTE}:track"
SAID = "Переключаю на следующий трек."
PHRASES = ("следующий трек", "робот давай другую песню", "переключи на следующий", "скипни")
NEW_MUSIC = ("generate_music", "request_music", "dj_set")


def _snap(agent: str = "personality", owners=OWNERS) -> SessionSnapshot:
    return SessionSnapshot(agent=agent, session_id="t", epoch=0, started_at=0.0, owners=owners)


def _form(text: str):
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=ROUTE)


@pytest.mark.parametrize("over_music", [False, True])
def test_the_next_track_is_its_own_family(over_music):
    for text in (*PHRASES, "хватит битбокса, следующий трек"):  # слово другой семьи путь хоста не перебивает
        assert kn.sing_family(ROUTE, over_music, text) == "next"


def test_the_form_has_neither_new_music_nor_a_performance():
    """Мутация: оставить модели ``request_music`` — «другую песню» заказало бы отдельный трек поверх сета."""
    form = _form("следующий трек")
    assert form.sing_form.needs_tool == kn.EDIT_TOOL and form.sing_form.perform_closed
    assert set(form.closed_tools()) >= set(NEW_MUSIC)
    assert "perform" not in form_schema(kn.command_schema("json"), form)["properties"]
    offered = [tool.name for tool in form_tools([get_tool(name) for name in NEW_MUSIC], form, "personality", OWNERS)]
    assert offered == [kn.EDIT_TOOL]


@pytest.mark.parametrize("text", PHRASES)
def test_the_order_has_no_arguments(text):
    """Слова хода тулу подставляет хост (``heard_text``)."""
    order = code_order(_form(text), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [(kn.EDIT_TOOL, {})]
    assert order.speech is None and order.perform is None


def test_the_next_track_is_asked_from_the_chat_too():
    assert code_order(_form("следующий трек"), _snap(agent=kn.TEXT_CHANNEL_AGENT)) is not None
    silent = tuple(owner for owner in OWNERS if owner != "music")
    assert code_order(_form("следующий трек"), _snap(owners=silent)) is None


class _Ports:
    """Порты хода: модель не спрашивают, тул отвечает фразой исхода."""

    def __init__(self):
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(tools)
        raise AssertionError("модель спрошена")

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


def test_the_turn_goes_without_the_model_and_says_the_phrase_of_the_code():
    ports, session = _Ports(), Session("personality", owners=OWNERS)
    session.set_music(MusicStateRef("playing", title="Космос", dj=True))

    def host(text, recent, playing, voiced=False, in_set=False):
        return ROUTE if in_set else ""

    engine = TurnEngine(session, ports, system_prompt="Ты робот.", sing=host)
    done = asyncio.run(engine.run(Addressed("робот следующий трек", VOICE)))
    assert ports.asked == [] and ports.executed == [(kn.EDIT_TOOL, {})] and ports.said == [SAID]
    assert (done.stage, done.status, done.llm_calls, done.reason) == ("done", "finished", 0, "code_order")
