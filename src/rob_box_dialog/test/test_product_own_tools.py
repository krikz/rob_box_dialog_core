"""Чужих продукту тулов код не заказывает и форма не требует, а его тул, который говорит сам, — это слова
(ADR-0148, ADR-0167; krikz/rob_box_station).

Колонка поднимает ядро с v0.7.13 до свежего. Владельцы у неё — речь, память, часы, поиск, батарея и свои тулы; звуков
каталога, лица и Химеры робота (``play_sound``, ``play_animation``, ``chimera_perform``) нет. Проверка договора
26.12.2026 нашла три места, где ядро об этом забывало: код добавлял к команде звук и сцену; форма «скажи химерой …»
требовала ``chimera_perform``, и ответ своим тулом колонки был нарушением на каждом повторе; тул, чей успех код не
объявляет (``SILENT_DONE_TOOLS``), считался молчанием, хотя говорит он сам. У робота оба тула есть, и список таких
действий прежний, — для него всё как было, это тоже проверено здесь.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import siren_ask, speech_show
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, Form, Invalid, ToolCall, form_schema, parse, validate
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.turn import Answer, TurnEngine, command_form, sound_owed

#: Владельцы тулов колонки (``station_setup.PROFILE_OWNERS``): ни звуков каталога, ни лица, ни музыки робота.
STATION = ("speech", "memory", "clock", "web", "battery")
SIREN = "Включи сирену и мигалку"
TELL_AND_SHOW = "Расскажи анекдот и покажи весёлую анимацию"
SAY_BY_CHIMERA = "Скажи химерой, что всё готово"
JOKE = "Заходит робот в бар."


class Ports:
    """Один ответ модели на каждый вызов; исполненное и сказанное — доказательство."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.executed, self.said = [], []

    async def ask(self, messages, tools, timeout_s):
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [a.tool for a in actions]
        return [
            ActionResult(
                f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool], "done", None, {}
            )
            for n, a in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return "sp"

    def perform(self, turn_id, epoch, perf, edit):
        return {"status": "started"}

    def stop_perform(self, how):
        return False

    def __getattr__(self, name):
        if name in ("stage", "cancel_speech", "intent"):
            return lambda *args, **kwargs: None
        raise AttributeError(name)


def _run(text, answer, owners):
    ports = Ports([Answer(answer, "deepseek")])
    engine = TurnEngine(Session("personality", owners=owners), ports, system_prompt="Ты колонка.")
    asyncio.run(engine.run(Addressed(text, VOICE)))
    return ports


def _form(text, owners, sing=""):
    from rob_box_dialog.turn import _Turn

    snap = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=owners)
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), snap, sing=sing)


@pytest.mark.parametrize("text", [SIREN, TELL_AND_SHOW])
def test_the_code_adds_no_call_the_product_cannot_execute(text):
    """Слова модели звучат, а звука и сцены, которых у колонки нет, код не заказывает."""
    ports = _run(text, Command(speech=JOKE), STATION)
    assert ports.executed == []
    assert ports.said == [JOKE]


def test_the_robot_still_gets_both_calls_from_the_code():
    assert _run(SIREN, Command(speech=JOKE), OWNERS).executed == ["play_animation", "play_sound"]
    assert _run(TELL_AND_SHOW, Command(speech=JOKE), OWNERS).executed == ["play_animation"]


def test_a_product_with_sounds_and_no_face_gets_the_sound_alone():
    """Звук и сцена — тулы разных владельцев: чего нет, того нет, остальное исполняется."""
    assert _run(SIREN, Command(speech=JOKE), (*STATION, "sound")).executed == ["play_sound"]
    assert siren_ask.owed(SIREN, (), (), {kn.SHOW_TOOL}) == (None, True)
    assert siren_ask.owed(SIREN, (), ()) == ("robot_alert", True)  # без сверки — как раньше


@pytest.mark.parametrize("text", [SIREN, TELL_AND_SHOW])
def test_a_salvaged_command_gets_no_foreign_call_either(text):
    """Повторы моста кончились: спасённым действиям чужой звук и чужая сцена тоже не нужны."""
    invalid = Invalid("speech_with_actions")
    assert _run(text, invalid, STATION).executed == []
    assert _run(text, invalid, OWNERS).executed != []
    assert speech_show.salvage_with_show(TELL_AND_SHOW, (), (), STATION) == ()


def test_chimera_named_in_words_does_not_require_a_tool_the_product_lacks():
    """«Скажи химерой …» на колонке: формы пения нет, ответ словами годится, схема команды — полная."""
    form = _form(SAY_BY_CHIMERA, STATION)
    assert form.sing_form is None and form.closed_tools() == ()
    full = kn.command_schema("json")
    assert form_schema(full, form)["properties"].keys() == kn.without_fields(full, form.closed())["properties"].keys()
    assert isinstance(validate(parse({"speech": "Всё готово"}), ["set_volume"], form=form), Command)


def test_the_robot_says_it_in_her_voice_and_needs_no_tool_either():
    """У робота Химера говорит саму реплику (``turn.says_as_chimera``): тула для этого нет."""
    form = _form(SAY_BY_CHIMERA, OWNERS)
    assert form.sing_form is None
    assert isinstance(validate(parse({"speech": "Всё готово"}), [kn.CHIMERA_TOOL], form=form), Command)


@pytest.mark.parametrize("text", ["Зачитай битбокс", "Зарычи как аллигатор", "Спой хором катюшу"])
def test_other_families_of_words_need_their_tool_too(text):
    """Битбокс, существо и хор — те же слова и те же тулы робота: без них форму слова не выбирают."""
    assert _form(text, STATION).sing_form is None
    assert _form(text, OWNERS).sing_form is not None


def test_the_path_of_the_host_stays_when_words_ask_for_a_missing_tool():
    """Хост решил «живое пение», а хора у продукта нет — поёт сам: обязательно выступление, а не чужой тул."""
    form = _form("Спой химерой песню про енота", STATION, sing="live:song")
    assert form.sing_form is not None and form.sing_form.needs_perform and form.sing_form.needs_tool == ""
    schema = form_schema(kn.command_schema("json"), form)
    assert "perform" in schema["required"]
    lines = ["Енот идёт по крыше.", "Енот поёт потише.", "Луна его услышит."]
    sung = {"perform": {"kind": "song", "segments": lines, "backing": "calm"}}
    assert isinstance(validate(parse(sung), [], form=form), Command)


def test_a_call_of_the_model_is_kept_as_it_is():
    """Правило — о том, что добавляет код. Свой вызов модели он не трогает: чужой ей не предложат и так."""
    call = ToolCall("set_volume", {"action": "louder"})
    assert _run(SIREN, Command(actions=(call,)), STATION).executed == ["set_volume"]


def test_a_tool_that_speaks_itself_answers_the_ask_to_speak(monkeypatch):
    """«Скажи химерой доброе утро»: тул колонки говорит сам, код об успехе молчит (``SILENT_DONE_TOOLS``) — это ответ
    словами. Тулом-говоруном здесь работает ``set_volume``: каталог ядра тулов колонки не знает."""
    from rob_box_dialog.turn import _Turn

    monkeypatch.setattr(kn, "SILENT_DONE_TOOLS", (*kn.SILENT_DONE_TOOLS, "set_volume"))
    spoken = Command(actions=(ToolCall("set_volume", {"action": "louder"}),))
    assert isinstance(validate(spoken, ["set_volume"], form=Form(needs_speech=True)), Command)
    turn = _Turn("t1", 0, "Который час?", VOICE, deadline=None)
    turn.queried = [ActionResult("t1/0", 0, "personality", "get_current_time", "query", "done", None, {})]
    snapshot = Session("personality", owners=STATION).snapshot
    assert not sound_owed(snapshot, turn, spoken)


def test_a_sound_and_a_scene_are_still_no_words():
    assert set(kn.WORDLESS_TOOLS) == set(kn.SILENT_DONE_TOOLS) | set(kn.INAUDIBLE_TOOLS)  # у робота список прежний
    for name, args in ((kn.SOUND_TOOL, {"sound": "ui_bell"}), (kn.SHOW_TOOL, {"animation": "happy"})):
        refused = validate(Command(actions=(ToolCall(name, args),)), [name], form=Form(needs_speech=True))
        assert refused.reason == kn.VIOLATION_SPEECH_ASKED
