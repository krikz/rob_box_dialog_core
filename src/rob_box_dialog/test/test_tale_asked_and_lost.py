"""Две потери просьбы о сказке: метка истории вместо сказки и «Игорёк, давай» в пустоту.

Колонка в дороге, 30.12.2026 (журнал её хоста, время московское):

    12:15:27 «расскажи трой крайм историю для детей новогоднюю» → «[ответ действием: perform tale — сделано]» → «Не расслышал»
    12:24:35 «расскажи хорошую сказку про паспорт и про машу» → та же метка → «Что-то не уловил, скажи ещё раз»
    12:26:37 «расскажи новогоднюю сказку про паспорт и машу» → та же метка
    12:19:57 «расскажи сказку про демонов» → «Сказку про демонов — извольте, …» и тишина
    12:20:22, 12:20:43 «Игорек давай» → ход без слов, дважды

Метку ставит окно за код (``knowledge.WINDOW_LABEL_HEADS``): в истории прошлая сказка записана ею, и модель повторяет запись.
"""

import asyncio

import pytest

from rob_box_dialog import ask_reply
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import BARE_WAKE, NO_WAKE, VOICE, Addressed, NotAddressed, decide_in_session
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.command import Command, Form, Invalid, explain, parse, turn_form, validate
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, settle
from rob_box_dialog_host import command_bridge
from rob_box_dialog_host.command_bridge import CommandModeLLM
from rob_box_llm.provider import LLMMessage, LLMResponse, ProviderCapabilities, ToolCall
from rob_box_llm.providers.fake import FakeLLMProvider
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 - тестовый профиль робота
from stop_stand import Ports, engine_for  # noqa: E402

LABEL = "[ответ действием: perform tale — сделано]"
PROMISE = "Сказку про демонов — извольте, с одной оговоркой: у меня они будут скорее озорные, чем кровожадные."
TALE = {"kind": "tale", "backing": "none", "cast": [],
        "segments": ["Жили-были в старом овраге три демона.", "И были они не злые, а просто невоспитанные."],
        "role_per_segment": ["", ""]}


# --- метка вместо ответа ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("command", [
    Command(speech=LABEL),
    Command(speech="[Ответ действием: play_sound — сделано]"),
    Command(speech=f"Рассказываю! {LABEL}"),
    Command(speech="[ответ лицом: сцена лица — показано]"),
    Command(speech="[говорю сейчас, ещё не досказал: Жили-были"),
], ids=["tale", "capital", "beside_words", "face", "sounding"])
def test_a_label_of_the_history_is_not_an_answer(command):
    checked = validate(command, ())
    assert isinstance(checked, Invalid) and checked.reason == kn.VIOLATION_LABEL_REPLY
    assert kn.LABEL_REPLY_HINT in explain(checked)


@pytest.mark.parametrize("speech", [
    "Жили-были три демона.", "[смеётся] Ну и вопрос!", "Мой ответ действием: сейчас спляшу.", "Ответ лицом ты уже видел."])
def test_ordinary_words_are_not_a_label(speech):
    checked = validate(Command(speech=speech), ())
    assert not isinstance(checked, Invalid) or checked.reason != kn.VIOLATION_LABEL_REPLY


def test_the_label_beside_the_tale_is_dropped_and_the_tale_is_told():
    checked = validate(parse({"speech": LABEL, "perform": TALE}), ())
    assert isinstance(checked, Command), checked
    assert checked.speech is None and checked.perform is not None and "speech.label" in checked.dropped


def test_every_label_the_window_writes_is_known():
    """Метку окна строит код (``turn_log``): новая без записи в ``WINDOW_LABEL_HEADS`` снова прозвучит вместо ответа."""
    for mark in (kn.WINDOW_ACTIONS_REPLY, kn.WINDOW_FACE_REPLY, kn.WINDOW_SOUNDING_REPLY, *kn.WINDOW_SILENCE_MARKS.values()):
        assert mark.lower().startswith(kn.WINDOW_LABEL_HEADS), mark


def test_the_bridge_asks_the_model_again_and_gets_the_tale():
    """DeepSeek на сервере MiniMax: тул ``command`` предложен без принуждения, метка приходит голым текстом."""
    replies = [LLMResponse(content=LABEL, finish_reason="stop"),
               LLMResponse(content="", tool_calls=(ToolCall("c1", kn.COMMAND_TOOL, {"perform": TALE}),),
                           finish_reason="tool_calls")]
    asked, log = [], []

    async def model(messages, schemas, settings) -> LLMResponse:
        asked.append(list(messages))
        return replies[len(asked) - 1]

    inner = FakeLLMProvider(on_complete=model, name="deepseek-minimax",
                            capabilities=ProviderCapabilities(tools=True, tool_choice=False))
    bridge = CommandModeLLM(inner, log=log.append)
    history = [LLMMessage(role="system", content="Ты Игорёк."),
               LLMMessage(role="user", content="расскажи новогоднюю сказку"), LLMMessage(role="assistant", content=LABEL),
               LLMMessage(role="user", content="расскажи хорошую сказку про паспорт")]
    with turn_form(Form(passed=False)):  # реплика адресована: голые слова модели - речь, и метка сошла бы за неё
        response = asyncio.run(bridge.complete(history, tools=command_bridge._schemas(("get_current_time",))))
    assert isinstance(response.command, Command) and response.command.perform is not None, response.command
    assert len(asked) == 2 and kn.LABEL_REPLY_HINT in asked[1][-1].content
    assert any(f"invalid:{kn.VIOLATION_LABEL_REPLY}" in row for row in log)


# --- «Робот, давай» после слов робота ---------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def decided(session, text, t):
    heard = Heard(text=text, t=t, source="respeaker", utterance_id="u1")
    return decide_in_session(heard, Backlog(), ROBOT_WAKE, session.snapshot)


def finished(clock):
    session = Session("personality", clock=clock)
    ask_reply.said(session, "sp1")
    ask_reply.spoken(session, "sp1", len(PROMISE))
    return session


@pytest.mark.parametrize("text, said", [("Роббокс, давай", "давай"), ("Робот, ну давай!", "ну давай"), ("робот да", "да")])
def test_go_on_after_the_robots_words_answers_them(text, said):
    clock = Clock()
    out = decided(finished(clock), text, clock.now + 14)
    assert (out.text, out.source) == (said, VOICE)


@pytest.mark.parametrize("text", ["Роббокс", "Робот, ну?", "эй робот слушай"])
def test_a_bare_name_after_the_robots_words_is_still_a_call(text):
    clock = Clock()
    assert decided(finished(clock), text, clock.now + 5) == Addressed("", BARE_WAKE)


def test_without_the_name_nothing_changes_and_the_window_ends():
    """Окно - только для ответа с именем: «давай» без него робот по-прежнему не слышит, и микрофону окна не объявляют."""
    clock = Clock()
    session = finished(clock)
    assert decided(session, "давай", clock.now + 5) == NotAddressed(NO_WAKE)
    assert not ask_reply.armed(session.snapshot.top(kn.SAID_SCENE))
    late = clock.now + kn.IDENTITY_MIC_GRACE_S + kn.REPLY_WINDOW_S + 1
    assert decided(session, "Роббокс, давай", late) == Addressed("", BARE_WAKE)


def test_over_the_robots_own_words_the_name_is_a_call():
    """«Робот, да…» поверх его речи: человек ещё говорит, ответом «да» не становится."""
    clock = Clock()
    session = Session("personality", clock=clock)
    ask_reply.said(session, "sp1")
    assert decided(session, "Роббокс, да", clock.now + 1) == Addressed("", BARE_WAKE)
    ask_reply.spoken(session, "sp1", 0)
    assert session.snapshot.top(kn.SAID_SCENE) is None, "не прозвучало - отвечать не на что"


def run(ports, *turns, session=None):
    async def main():
        engine = engine_for(ports, session)
        for text in turns:
            await engine.run(Addressed(text, VOICE))
            await settle(engine)
            await asyncio.sleep(0)
        return engine

    return asyncio.run(main())


def test_the_live_case_the_promise_and_the_go_on():
    ports = Ports([Answer(parse({"speech": PROMISE}), "stub")])
    session = run(ports, "расскажи сказку про демонов").session
    assert ("say", PROMISE) in ports.log
    out = decided(session, "Роббокс, давай", session.now() + 14)
    assert (out.text, out.source) == ("давай", VOICE)

    ports.answers.append(Answer(parse({"speech": "Понял, начинаю."}), "stub"))
    run(ports, out.text, session=session)
    frame = session.snapshot.top(kn.SAID_SCENE)
    assert frame is not None and sum(f.kind == kn.SAID_SCENE for f in session.snapshot.scenes) == 1, "новые слова - новое окно"


@pytest.mark.parametrize("raw", [{"speech": "Рассказать ещё?"}, {"ask": {"expects": "free", "text": "Про кого сказку?"}}],
                         ids=["question", "ask"])
def test_a_question_keeps_its_own_window(raw):
    session = run(Ports([Answer(command_bridge.for_turn(parse(raw)), "stub")]), "расскажи сказку").session
    assert session.snapshot.top(kn.ASK_REPLY_SCENE) is not None and session.snapshot.top(kn.SAID_SCENE) is None
