"""«Спой хором …» заказывает код, без модели (rob_box_project#5542).

Живой ход 23.12.2026 19:28:08Z, «робот спой хором инспектор гаджет», форма ``choir`` (выступление закрыто, нужен
``request_music``). DeepSeek ответил ``perform`` со своим стишком и чужим полем ``title`` — разбор вернул
``unknown_field``; повтор — слова рядом с ``perform`` — ``perform_with_speech``. Повторы кончились, робот сказал «Не
понял, как это сделать. Скажи ещё раз?», песня не заказана.

Здесь: заказ собирает ход по словам человека; когда ход идёт модели, закрытое выступление отбрасывает разбор, и у
ответа одно нарушение — «нужен request_music».
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.code_order import asks_more, code_order
from rob_box_dialog.command import Command, ToolCall, parse, turn_form, validate
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, command_form, form_tools

HEARD = "робот спой хором инспектор гаджет"  # так STT отдал реплику
ORDER = {"tool": "request_music", "args": {"intent": "melody", "text": HEARD}}
VERSES = ["Инспектор Гаджет, он всегда на посту!", "Инспектор Гаджет спешит на звонок"]
#: Два ответа модели из живого хода: чужое поле в выступлении и слова рядом с выступлением.
FIRST = {"speech": "Запеваю хором про инспектора Гаджета!",
         "perform": {"kind": "song", "title": "Инспектор Гаджет", "segments": VERSES}}
SECOND = {"speech": "Запеваю хором про инспектора Гаджета!", "perform": {"kind": "song", "segments": VERSES}}
SAID = "Пою хором «Инспектор Гаджет»."


def _snap(agent: str = "personality", owners=OWNERS) -> SessionSnapshot:
    return SessionSnapshot(agent=agent, session_id="t", epoch=0, started_at=0.0, owners=owners)


def _form(text: str, sing: str = ""):
    return command_form(_Turn("t1", 0, text, VOICE, deadline=None), _snap(), sing=sing)


def _judged(answer, text: str = HEARD):
    """Ответ модели так, как его судит мост: разбор и проверка в форме хода."""
    form = _form(text, "live:song")
    tools = form_tools(available_tools(_snap(), text=text), form, "personality", OWNERS)
    with turn_form(form):
        return validate(parse(answer), [tool.name for tool in tools], form=form)


# --- заказ кодом ---


@pytest.mark.parametrize("text", [
    HEARD,
    "Робот, спой, пожалуйста, хором розовую пантеру",
    "спой хором",
    "а теперь хором",
    "спой хором я хочу быть с тобой",  # «хочу» — слово названия, а не вторая просьба
    "давай хором давай за жизнь",
    # новая песня: слова сочинит робот, модель хода не нужна (живой ход 24.12.2026 12:52:44Z)
    "робот с придумай и спой песню хором а мы пойдем с ребятами отмечать день космонавтики",
    "сочини песню и спой хором",
    "сочини песню про твой голос и спой хором",  # «голос» — о чём песня, а не просьба сменить голос
    "спой хором приглашение на день рождения под калинку",
])
def test_the_order_is_built_from_the_words_of_the_person(text):
    assert not asks_more(text)
    order = code_order(_form(text, "live:song"), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [
        ("request_music", {"intent": "melody", "text": text})]
    assert order.speech is None and order.perform is None


@pytest.mark.parametrize("text", [
    "спой хором нирвану и включи мигалку",
    "спой хором калинку погромче",
    "спой хором калинку и поезжай на кухню",
    "спой хором калинку и расскажи анекдот",
    "сочини песню про кота и спой хором и расскажи анекдот",
    "сочини песню про кота, спой хором и поезжай на кухню",
])
def test_a_second_request_goes_to_the_model(text):
    assert asks_more(text), text
    assert code_order(_form(text), _snap()) is None


@pytest.mark.parametrize("text", [
    "спой песню про кота", "расскажи про хор", "какая погода"])
def test_other_forms_are_not_ordered_by_code(text):
    assert code_order(_form(text), _snap()) is None


@pytest.mark.parametrize("text", [
    "робот спой аллигаторам какую нибудь интересную мелодию", "спой калинку птичкой", "зачитай рэпчик хором"])
def test_a_beast_and_a_choir_rap_are_ordered_by_code(text):
    """Живые ходы 26.12.2026: на первую просьбу модель прочитала стишок про аллигаторов."""
    order = code_order(_form(text), _snap())
    assert [(call.tool, dict(call.args)) for call in order.actions] == [
        ("request_music", {"intent": "melody", "text": text})]


def test_the_order_needs_the_tool_of_the_agent():
    """Музыки у продукта нет или агенту она закрыта — заказать нечем, ход идёт модели."""
    form = _form(HEARD)
    assert code_order(form, _snap()) is not None
    silent = tuple(owner for owner in OWNERS if owner != "music")
    assert len(silent) < len(OWNERS)
    assert code_order(form, _snap(owners=silent)) is None


def test_what_the_code_orders_without_the_model():
    """``piece`` - «сыграй калинку», пьеса из библиотек робота (rob_box_project#3609), ``render`` - «дальше
    вживую», ``next`` - «следующий трек» (rob_box_project#6949), ``beatbox`` - «зачитай битбокс» (#5542). Крик зверя
    код заказывает тоже, но зверя называет реплика (``knowledge.creature_form``), в таблице форм его нет."""
    by_code = {name: form for name, form in kn.SING_FORMS.items() if form.code_args is not None}
    assert set(by_code) == {"choir", "piece", "render", "next", "beatbox"}
    assert all(form.needs_tool for form in by_code.values())


# --- ход целиком ---


class _Ports:
    def __init__(self, answers=(), status="done", reason=None, data=None):
        self.answers, self.outcome = list(answers), (status, reason, data or {"source_message": SAID})
        self.asked, self.executed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([tool.name for tool in tools])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [(call.tool, dict(call.args)) for call in actions]
        return [
            ActionResult(f"{turn_id}/{at}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                         *self.outcome)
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


def _turn(ports, text, **addressed):
    engine = TurnEngine(Session("personality", owners=OWNERS), ports, system_prompt="Ты робот.",
                        sing=lambda text, recent, playing: "live:song")
    return asyncio.run(engine.run(Addressed(text, VOICE, **addressed)))


def test_the_live_phrase_is_ordered_without_the_model():
    ports = _Ports()
    done = _turn(ports, HEARD)
    assert ports.asked == []  # LLM не звали
    assert ports.executed == [("request_music", {"intent": "melody", "text": HEARD})]
    assert ports.said == [SAID]  # фраза владельца из исхода, одна
    assert (done.stage, done.status, done.llm_calls, done.reason) == ("done", "finished", 0, "code_order")


def test_a_phrase_with_a_second_request_reaches_the_model():
    """Мутация: убрать ``asks_more`` — мигалку никто не включит."""
    text = "робот спой хором нирвану и включи мигалку"
    ports = _Ports([Answer(Command(actions=(ToolCall("request_music", {"intent": "melody", "text": text}),)))])
    _turn(ports, text)
    assert len(ports.asked) == 1 and "request_music" in ports.asked[0]


def test_a_pickup_of_several_phrases_reaches_the_model():
    """Голое «робот» подхватило две фразы: какая из них просьба, решает модель."""
    picked = ({"text": "спой хором инспектор гаджет"}, {"text": "а потом пойдём обедать"})
    ports = _Ports([Answer(Command(actions=(ToolCall("request_music", ORDER["args"]),)))])
    _turn(ports, "спой хором инспектор гаджет а потом пойдём обедать", pickup=True, picked=picked)
    assert len(ports.asked) == 1

    ports = _Ports()
    _turn(ports, "спой хором инспектор гаджет", pickup=True, picked=picked[:1])
    assert ports.asked == [] and [tool for tool, _ in ports.executed] == ["request_music"]


# --- ход модели: закрытое выступление ---


@pytest.mark.parametrize("answer", [FIRST, SECOND])
def test_the_live_answers_get_one_violation_that_names_the_order(answer):
    """До правки: ``unknown_field (perform: title)``, на повторе — ``perform_with_speech``; о заказе — ни слова."""
    bounced = _judged(answer)
    assert not isinstance(bounced, Command)
    assert bounced.reason == kn.VIOLATION_SING_ROUTE
    assert bounced.violations[0].allowed == ("request_music",)
    assert "request_music" in bounced.detail


def test_a_performance_beside_the_order_is_dropped():
    cmd = _judged({**FIRST, "actions": [ORDER]})
    assert isinstance(cmd, Command), cmd
    assert cmd.perform is None and cmd.speech is None
    assert {"perform", "speech"} <= set(cmd.dropped)
    assert [action.tool for action in cmd.actions] == ["request_music"]


def test_an_edit_of_a_running_performance_keeps_its_field():
    """Правка идущего выступления — не новая просьба: форма её не судит, выступление на месте."""
    with turn_form(_form(HEARD)):
        cmd = parse({"edit_pending": True, "perform": {"kind": "song", "segments": VERSES}})
    assert isinstance(cmd, Command), cmd
    assert cmd.perform is not None and "perform" not in cmd.dropped


def test_other_forms_keep_the_performance():
    with turn_form(_form("спой песню про кота", "live:song")):
        cmd = parse({"perform": {"kind": "song", "segments": VERSES}})
    assert isinstance(cmd, Command), cmd
    assert cmd.perform is not None and "perform" not in cmd.dropped
