"""Вопрос тула как окно ответа (#4062; ADR-0148: фразу об успехе строит код из результата).

Живой робот 27.10 14:47: «Робот, удали из библиотеки трек X» → тул спросил «Удалить «X»? Скажи «да, удаляй».», а на
«Робот, да, удаляй» ``music_library`` не было в срезе хода, модель сказала «Удаляю все четыре…» без вызова тула -
треки остались. Здесь ход целиком на фейковых портах: владелец библиотеки ведёт себя как тул (без ``confirm``
спрашивает, ``confirm`` после вопроса удаляет), и проверяется ПОВЕДЕНИЕ: что удалено, что сказано, сколько вызовов LLM.
"""

import asyncio
from types import SimpleNamespace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog import tool_ask
from rob_box_dialog.address import (ALONE_PHRASE, ASK_REPLY, BACKLOG_PICKUP, BARE_WAKE, GREETING_REPLY,
                                    IDENTITY_ANSWER, NO_WAKE, PERFORM_ANSWER, SOURCE_OPERATOR, SOURCE_TELEGRAM, VOICE,
                                    Addressed, NotAddressed, decide_in_session)
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.command import Ask, Command, Expression, ToolCall
from rob_box_dialog.memory import bind_person, unbound_reason
from rob_box_dialog.respond import (ActionResult, asks, failed, outcome_emotion, person_forgotten,
                                    phrase_from_result, phrase_key)
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.turn import Answer, TurnEngine, command_face, forgot_before
from rob_box_dialog.turn_log import TurnLog

QUESTION = "Удалить «Кот и ёж»? Скажи «да, удаляй»."  # литерал, а не сборка из каталога: ловит дрейф ru.yaml
DELETED = "Удалил «Кот и ёж» из библиотеки."
KEPT = "Не удаляю."
NEUTRAL = Expression().emotion  # лицо команды модели по умолчанию
ASKING = "neutral"  # эмоция речи вопроса тула - литерал: ловит дрейф ToolQuestion.emotion
ASK_DELETE = ToolCall("music_library", {"action": "delete", "track_id": "t-1"})
CONFIRM_DELETE = ("music_library", {"action": "delete", "track_id": "t-1", "confirm": True})


class Library:
    """Владелец библиотеки как тул ``music_library``: без ``confirm`` спрашивает (``needs_confirmation``), ``confirm``
    после вопроса о том же треке удаляет; ``forget`` - тул потерял вопрос (перезапуск) и спросит снова."""

    def __init__(self):
        self.tracks = {"t-1": "Кот и ёж", "t-2": "Дождь"}
        self.asked = set()

    def __call__(self, args):
        track_id, title = args.get("track_id"), self.tracks.get(args.get("track_id"), "")
        if args.get("action") != "delete":
            return "done", None, {}
        if args.get("confirm") is True and track_id in self.asked:
            self.asked.discard(track_id)
            del self.tracks[track_id]
            return "done", None, {"track_id": track_id, "title": title}
        self.asked.add(track_id)
        return "rejected", "needs_confirmation", {"track_id": track_id, "title": title}


class Ports:
    """Транспорт хода: ответы LLM по очереди; исполнитель отдаёт результат как настоящий (класс ТУЛА, данные =
    аргументы вызова поверх ответа тула); речь записывается с эмоцией. ``during_execute`` - что случится, пока тул
    отвечает (стоп)."""

    def __init__(self, library, answers=()):
        self.library = library
        self.answers = list(answers)
        self.asked, self.executed, self.said = [], [], []
        self.during_execute = None

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([t.name for t in tools])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        self.executed.append([(a.tool, dict(a.args)) for a in actions])
        if self.during_execute is not None:
            self.during_execute()
        out = []
        for n, a in enumerate(actions):
            status, reason, data = self.library(dict(a.args))
            out.append(ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool],
                                    status, reason, {**dict(a.args), **data}))
        return out

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append((text, emotion))
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return None


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _engine(ports, clock=None):
    ids = iter(f"t{n}" for n in range(1, 100))
    session = Session("personality", clock=clock or Clock())
    return TurnEngine(session, ports, system_prompt="Ты робот.", new_id=lambda: next(ids))


def _run(engine, text, source=VOICE):
    return asyncio.run(engine.run(Addressed(text, source, pickup=source == BACKLOG_PICKUP)))


def _confirmed(ports):
    """Подтверждённые вызовы удаления, что ушли исполнителю."""
    return [c for batch in ports.executed for c in batch if c[1].get("confirm")]


def _asked_to_delete(answers=(), expression=Expression()):
    """Шаг 1: модель зовёт ``delete`` без ``confirm``, тул спрашивает. Возвращает (движок, порты, владелец)."""
    library = Library()
    clock = Clock()
    ports = Ports(library, [Answer(Command(actions=(ASK_DELETE,), expression=expression), "deepseek"), *answers])
    engine = _engine(ports, clock)
    _run(engine, "Робот, удали из библиотеки трек «Кот и ёж»")
    engine.clock = clock
    return engine, ports, library


# ---------------------------------------------------------------------------------------------------------------
# шаг 1: вопрос тула - фраза из каталога, окно открыто, лицо не грустное
# ---------------------------------------------------------------------------------------------------------------

def test_tool_question_is_said_and_opens_the_answer_window():
    engine, ports, library = _asked_to_delete()
    assert [text for text, _ in ports.said] == [QUESTION]
    assert library.tracks["t-1"] == "Кот и ёж", "вопрос ничего не удаляет"
    asked = tool_ask.pending(engine.session)
    assert (asked.tool, asked.reason, dict(asked.args)) == ("music_library", "needs_confirmation",
                                                            {"action": "delete", "track_id": "t-1"})
    frame = engine.session.snapshot.top(kn.TOOL_ASK_SCENE)
    assert frame.ttl_until == pytest.approx(engine.clock.now + kn.TOOL_ASK_TTL_S)


QUESTION_RESULT = ActionResult("t1/0", 0, "personality", "music_library", "action.local", "rejected",
                               "needs_confirmation", {"action": "delete", "track_id": "t-1", "title": "Кот и ёж"})


@pytest.mark.parametrize("face", [Expression(), Expression(emotion="happy"), Expression(emotion="sad")])
def test_question_is_said_with_the_questions_emotion_not_the_models(face):
    """Вопрос на подтверждение - не провал и не настроение модели (ревью PR #4100: с ``happy`` модели вопрос звучал
    радостно): речь - эмоцией вопроса (нейтрально), лицо модели итог не красит (как у провала)."""
    engine, ports, _ = _asked_to_delete(expression=face)
    assert ports.said == [(QUESTION, ASKING)]
    assert command_face(face, [QUESTION_RESULT]) is None


def test_question_result_is_asking_and_a_real_refusal_is_still_sad():
    refusal = ActionResult("t1/0", 0, "personality", "music_library", "action.local", "rejected", "disk_on_fire",
                           {"action": "delete", "track_id": "t-1"})
    assert asks(QUESTION_RESULT) and not failed(QUESTION_RESULT)
    assert phrase_from_result(QUESTION_RESULT).text == QUESTION
    assert phrase_from_result(QUESTION_RESULT).emotion == ASKING == outcome_emotion([QUESTION_RESULT], "happy")
    assert not asks(refusal) and failed(refusal) and phrase_from_result(refusal).emotion == "sad"
    assert outcome_emotion([QUESTION_RESULT, refusal], "happy") == "sad", "провал рядом с вопросом - грустно"


def test_question_emotion_is_a_face_and_not_sadness():
    for question in kn.TOOL_QUESTIONS.values():
        assert question.emotion in kn.EMOTIONS and question.emotion != "sad"


# ---------------------------------------------------------------------------------------------------------------
# шаг 2: «да» исполняет код, «нет» - фраза кода; LLM не зовётся
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Робот, да, удаляй", "да", "удаляй", "Робот, да, удаляй эту песню.", "ага, удали её насовсем", "Да, удаляй!",
    "давай, стирай", "да, удаляй трек",
])
def test_yes_deletes_by_code_and_the_phrase_comes_from_the_result(text):
    engine, ports, library = _asked_to_delete()
    agg = _run(engine, text)
    assert "t-1" not in library.tracks and library.tracks == {"t-2": "Дождь"}, "удалён ровно спрошенный трек"
    assert ports.executed[-1] == [("music_library", {"action": "delete", "track_id": "t-1", "confirm": True})]
    assert ports.said[-1] == (DELETED, None)
    assert agg.llm_calls == 0 and len(ports.asked) == 1, "подтверждение не идёт через LLM"
    assert tool_ask.pending(engine.session) is None, "ответ снимает окно"


@pytest.mark.parametrize("text", ["нет", "Робот, не надо", "нет, не удаляй", "отмена", "оставь", "нет, удали"])
def test_no_keeps_the_track_and_code_says_so(text):
    engine, ports, library = _asked_to_delete()
    agg = _run(engine, text)
    assert library.tracks["t-1"] == "Кот и ёж"
    assert len(ports.executed) == 1, "тул на «нет» не зовётся"
    assert ports.said[-1] == (KEPT, None) and agg.llm_calls == 0
    assert tool_ask.pending(engine.session) is None


def test_yes_after_the_window_expired_deletes_nothing():
    """Окно истекло: «да, удаляй» - обычная реплика к LLM без вопроса; модель удалять нечего не зовёт - трек цел."""
    engine, ports, library = _asked_to_delete([Answer(Command(speech="А что удалить?"), "deepseek")])
    engine.clock.now += kn.TOOL_ASK_TTL_S + 1
    agg = _run(engine, "Робот, да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and len(ports.executed) == 1
    assert agg.llm_calls == 1 and ports.said[-1] == ("А что удалить?", NEUTRAL)


def test_answer_does_not_carry_to_a_second_yes():
    """Окно - на один ответ: второе «да» (уже без вопроса) ничего не подтверждает кодом."""
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Что удалить?"), "deepseek")])
    _run(engine, "да, удаляй")
    _run(engine, "да, удаляй")
    assert [c for batch in ports.executed for c in batch if c[1].get("confirm")] == [
        ("music_library", {"action": "delete", "track_id": "t-1", "confirm": True})]
    assert len(ports.asked) == 2


def test_tool_asking_again_on_the_confirmed_call_reopens_the_window():
    """Тул потерял вопрос (перезапуск) и спросил снова: звучит вопрос, окно открыто заново, ничего не удалено."""
    engine, ports, library = _asked_to_delete()
    library.asked.clear()
    _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж"
    assert ports.said[-1] == (QUESTION, ASKING), "вопрос тула и на пути ответа - эмоцией вопроса"
    assert tool_ask.pending(engine.session) is not None
    _run(engine, "да, удаляй")
    assert "t-1" not in library.tracks and ports.said[-1] == (DELETED, None)


def test_yes_in_silence_confirms_nothing():
    engine, ports, library = _asked_to_delete()
    engine.session.push_scene("Silence", "user")
    assert tool_ask.pending(engine.session) is None, "тишина снимает окно"
    _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and len(ports.executed) == 1 and ports.said == [(QUESTION, ASKING)]


# ---------------------------------------------------------------------------------------------------------------
# чужое «да» необратимое не подтверждает (ревью PR #4100, блокирующее)
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("source", [IDENTITY_ANSWER, GREETING_REPLY, PERFORM_ANSWER, BACKLOG_PICKUP])
def test_yes_from_another_window_or_the_backlog_deletes_nothing(source):
    """(a) «да» без вейка в окне ДРУГОГО вопроса робота («это ты, Саша?», приветствие, «выключить и зачитать?») или
    подхваченная из бэклога чужая фраза - ответ не тулу: трек цел, подтверждения нет, ход идёт своим путём."""
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Угу."), "deepseek")])
    _run(engine, "да", source)
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == []
    assert tool_ask.pending(engine.session) is not None, "окно ждёт ответа от того, кто может ответить"


@pytest.mark.parametrize("source, answers", [
    (VOICE, True), (ASK_REPLY, True), (ALONE_PHRASE, True), (SOURCE_TELEGRAM, True), (SOURCE_OPERATOR, True),
    (IDENTITY_ANSWER, False), (GREETING_REPLY, False), (PERFORM_ANSWER, False), (BACKLOG_PICKUP, False),
    (BARE_WAKE, False),
])
def test_who_may_answer_the_tools_question(source, answers):
    engine, _, _ = _asked_to_delete()
    assert (tool_ask.reply(engine.session, "да, удаляй", source) is not None) is answers


def test_answer_sources_are_the_wake_a_channel_and_the_window_of_this_very_question():
    assert set(tool_ask.ANSWER_SOURCES) == {VOICE, ASK_REPLY, ALONE_PHRASE, SOURCE_TELEGRAM, SOURCE_OPERATOR}


def _heard(engine, text, after_s=2.0):
    """Фраза без вейка через ``after_s`` после последней реплики робота: ход или не адресована."""
    heard = Heard(text=text, t=engine.session.now() + after_s, source="respeaker", utterance_id="u1")
    return decide_in_session(heard, Backlog(), ("робот",), engine.session.snapshot)


@pytest.mark.parametrize("said, left", [("да, удаляй", False), ("нет, не надо", True)])
def test_right_after_the_question_the_answer_needs_no_wake(said, left):
    """Правило владельца 13.12.2026: вейк нужен всегда, кроме случая, когда робот сам спросил и ждёт. Сухой стенд
    27.12.2026: «Стереть всё…? Скажи «да, забудь».» → «Да, забудь» - ``no_wake``, тишина (rob_box_project#7152)."""
    engine, ports, library = _asked_to_delete()
    assert _heard(engine, said) == NotAddressed(NO_WAKE), "вопрос ещё звучит"
    engine.speech_ended("sp1", len(QUESTION))
    assert _heard(engine, said) == Addressed(said, ASK_REPLY, utterance_id="u1")
    assert _heard(engine, said, kn.REPLY_WINDOW_S + 5) == NotAddressed(NO_WAKE), "окно кончилось"
    _run(engine, said, ASK_REPLY)
    assert ("t-1" in library.tracks) is left and ports.said[-1][0] == (KEPT if left else DELETED)
    assert engine.session.snapshot.top(kn.ASK_REPLY_SCENE) is None


@pytest.mark.parametrize("after_s, sounded", [(1.0, False), (2.0, True), (kn.REPLY_WINDOW_S + 20, True)])
def test_yes_after_the_name_confirms_over_the_question_and_after_its_window(after_s, sounded):
    """«Робот, да» - тот же ответ, что «Робот, да, удаляй»: пока вопрос звучит, сразу после него и когда окно без вейка уже
    кончилось, а вопрос тула ещё открыт (``TOOL_ASK_TTL_S``). До правки - голый вейк: трек оставался, робот молчал."""
    engine, ports, library = _asked_to_delete()
    if sounded:
        engine.speech_ended("sp1", len(QUESTION))
    addressed = _heard(engine, "робот да", after_s)
    assert (addressed.text, addressed.source) == ("да", VOICE)
    _run(engine, addressed.text, addressed.source)
    assert "t-1" not in library.tracks and ports.said[-1][0] == DELETED


def test_guests_talking_about_the_robot_confirm_nothing():
    """«Это робот?» - «Да, робот»: согласия роботу тут нет."""
    engine, _, library = _asked_to_delete()
    engine.speech_ended("sp1", len(QUESTION))
    assert _heard(engine, "да робот").source == BARE_WAKE
    assert library.tracks["t-1"] == "Кот и ёж"


def test_tool_asking_again_waits_for_an_answer_without_the_wake_too():
    engine, ports, library = _asked_to_delete()
    library.asked.clear()
    _run(engine, "да, удаляй")
    engine.speech_ended("sp2", len(QUESTION))
    assert _heard(engine, "да") == Addressed("да", ASK_REPLY, utterance_id="u1")


FORGET_ALL = ToolCall(kn.MEMORY_FORGET_TOOL, {"everything": True})


@pytest.mark.parametrize("answered, erased", [("spk_sasha", True), ("spk_boris", False), (None, False)])
def test_only_the_one_who_was_asked_lets_the_robot_forget(answered, erased):
    """Спросили Сашу, «да, забудь» сказал Борис: тул привязан к собеседнику хода, и ушли бы записи Бориса."""
    def memory(args):
        if args.get("confirm"):
            return "done", None, {"forgot": ["Любит чай"], "count": 1}
        return "rejected", kn.FORGET_CONFIRM_REASON, {"count": 1}

    ports = Ports(memory, [Answer(Command(actions=(FORGET_ALL,)), "deepseek")])
    engine = _engine(ports)
    engine.session.set_speaker(SpeakerRef(person_ref="spk_sasha", name_state="confirmed"))
    _run(engine, "Робот, забудь всё, что ты обо мне знаешь")
    engine.session.set_speaker(SpeakerRef(person_ref=answered, name_state="confirmed" if answered else "unknown"))
    _run(engine, "Робот, да, забудь")
    assert bool(_confirmed(ports)) is erased
    assert ports.said[-1][0] == ("Стёр всё, что записал о тебе, записей: 1. Имя и голос помню — скажи «забудь меня», "
                                 "сотру и их." if erased else "Говорил другой человек, поэтому не стираю.")
    # следующий ход: «всё стёр» - рассказ о сделанном, если стёр и стирать снова не просят
    for words, told in (("что ты обо мне знаешь?", erased), ("удали точку холл", False)):
        assert forgot_before(engine, SimpleNamespace(source=VOICE, text=words, turn_id="next")) is told


class BoundPorts(Ports):
    """Исполнитель, который привязывает тул памяти к собеседнику снимка, как настоящий (``execute.Executor``)."""

    async def execute(self, actions, snapshot, turn_id):
        (call,) = actions
        args = bind_person(call, snapshot)
        if args is not None:
            return await super().execute((ToolCall(call.tool, args),), snapshot, turn_id)
        return [ActionResult(f"{turn_id}/0", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                             "rejected", unbound_reason(snapshot), dict(call.args))]


@pytest.mark.parametrize("person, state, said", [
    ("spk_sasha", "tentative", "Стёр всё, что записал о тебе, записей: 1. Имя и голос помню — скажи «забудь меня», "
                               "сотру и их."),
    ("spk_boris", "tentative", "Говорил другой человек, поэтому не стираю."),
    (None, "contested", "Говорил другой человек, поэтому не стираю."),
])
def test_a_short_yes_is_enough_for_the_one_who_was_asked(person, state, said):
    """Живой робот 28.12.2026, гость Федот: «сотри всё, что ты знаешь обо мне» → вопрос → «да, забудь». На секунде речи
    тот же голос дал 0,75 - гипотезу, и робот ответил «Голос знакомый, но не уверен чей - стирать не буду» на свой же
    вопрос: стереть память вслух было нельзя."""
    def memory(args):
        if args.get("confirm"):
            return "done", None, {"forgot": ["Любит чай"], "count": 1}
        return "rejected", kn.FORGET_CONFIRM_REASON, {"count": 1}

    ports = BoundPorts(memory, [Answer(Command(actions=(FORGET_ALL,)), "deepseek")])
    engine = _engine(ports)
    engine.session.set_speaker(SpeakerRef(person_ref="spk_sasha", name_state="confirmed"))
    _run(engine, "Робот, сотри всё, что ты знаешь обо мне")
    engine.session.set_speaker(SpeakerRef(person_ref=person, name_state=state))
    _run(engine, "да, забудь", ASK_REPLY)
    assert ports.said[-1][0] == said
    owners = [args[kn.PERSON_ARG] for _tool, args in _confirmed(ports)]
    assert owners == (["spk_sasha"] if person == "spk_sasha" else [])


def test_an_unsure_voice_does_not_start_the_forgetting():
    """Просьба - не ответ: гипотезе голоса память не стирают и вопроса не задают."""
    ports = BoundPorts(lambda args: ("done", None, {}), [Answer(Command(actions=(FORGET_ALL,)), "deepseek")])
    engine = _engine(ports)
    engine.session.set_speaker(SpeakerRef(person_ref="spk_sasha", name_state="tentative"))
    _run(engine, "Робот, сотри всё, что ты знаешь обо мне")
    assert ports.said[-1][0] == "Голос знакомый, но не уверен чей — стирать не буду."
    assert ports.executed == [] and tool_ask.pending(engine.session) is None


def test_forget_me_forgets_the_talk_and_who_is_speaking():
    """«Забудь меня» (rob_box_project ADR-0123 §11): профиля больше нет. Собеседник снова незнакомец - иначе короткая
    следующая фраза осталась бы за стёртым профилем, - а слова прошлого разговора модель не видит. Журнал смены узнаёт
    о стирании из журнала ходов."""
    def memory(args):
        if args.get("confirm"):
            return "done", None, {"forgot": ["имя", "голос"], "me": True, "erased": "имя и голос",
                                  kn.PERSON_ARG: "spk_sasha"}
        return "rejected", kn.FORGET_ME_CONFIRM_REASON, {}

    ports = Ports(memory, [Answer(Command(speech="Понял."), "deepseek"),
                           Answer(Command(actions=(ToolCall(kn.MEMORY_FORGET_TOOL, {"me": True}),)), "deepseek")])
    engine, outcomes = _engine(ports), []
    engine.log = TurnLog(on_outcome=outcomes.append)
    engine.session.set_speaker(SpeakerRef(person_ref="spk_sasha", name_state="confirmed"))
    _run(engine, "Робот, я люблю чай")
    _run(engine, "Робот, забудь меня")
    assert "люблю чай" in str(engine.log.window()) and not any(map(person_forgotten, outcomes))
    epoch = engine.session.snapshot.epoch
    _run(engine, "да, забудь", ASK_REPLY)
    assert ports.said[-1][0] == "Забыл тебя: стёр имя и голос. Встретимся — познакомимся заново."
    assert engine.session.snapshot.speaker is None and engine.session.snapshot.epoch == epoch + 1
    assert "люблю чай" not in str(engine.log.window()) and "забудь меня" not in str(engine.log.window())
    assert [r.data[kn.PERSON_ARG] for r in outcomes if person_forgotten(r)] == ["spk_sasha"]


def test_models_new_question_takes_the_yes_away_from_the_tool():
    """(b) После вопроса тула модель спросила своё («Тогда, может, включить что-нибудь другое?», ``expects=yes_no``):
    «да» - ответ ей, а не подтверждение удаления."""
    other = Command(speech="Тогда, может, включить что-нибудь другое?",
                    ask=Ask(expects="yes_no", text="Тогда, может, включить что-нибудь другое?"))
    later = [Answer(Command(speech="Хорошо."), "deepseek") for _ in range(2)]
    engine, ports, library = _asked_to_delete([Answer(other, "deepseek"), *later])
    _run(engine, "а что ещё есть")
    assert engine.session.snapshot.pending_ask is not None and tool_ask.pending(engine.session) is None
    _run(engine, "да")
    _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == []


def test_stop_closes_the_tools_question():
    """(c) «Робот, стоп» после вопроса: окно снято, следующее «да, удаляй» - обычная реплика к LLM, трек цел."""
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Что удалить?"), "deepseek")])
    _run(engine, "стоп")
    assert tool_ask.pending(engine.session) is None
    agg = _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == [] and agg.llm_calls == 1


def test_silence_turn_closes_the_tools_question_for_good():
    """«Робот, помолчи» после вопроса, затем «Робот, говори»: окно не вернулось, «да, удаляй» трек не удаляет."""
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Что удалить?"), "deepseek")])
    _run(engine, "помолчи")
    assert engine.session.snapshot.top("Silence") is not None and tool_ask.pending(engine.session) is None
    _run(engine, "говори")
    assert engine.session.snapshot.top("Silence") is None
    _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == []


@pytest.mark.parametrize("kind, set_by", [("Identity", "code"), ("GreetingReply", "code"), ("PerformAsk", "code"),
                                          ("Silence", "user"), ("OperatorHold", "operator")])
def test_robots_other_question_silence_or_operator_close_the_window(kind, set_by):
    """Кадр нового вопроса робота, тишины или оператора снимает окно, и снятие кадра его не возвращает."""
    assert kind in kn.TOOL_ASK_CLOSED_BY
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Что удалить?"), "deepseek")])
    engine.session.push_scene(kind, set_by)
    assert tool_ask.pending(engine.session) is None
    engine.session.pop_scene(kind)
    assert tool_ask.pending(engine.session) is None
    _run(engine, "да, удаляй")
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == []


def test_frames_that_are_not_questions_keep_the_window():
    """Сцена диджея или персоны - не вопрос: окно ждёт ответа дальше."""
    engine, _, _ = _asked_to_delete()
    engine.session.push_scene("DJ", "code")
    assert tool_ask.pending(engine.session) is not None
    assert not {"DJ", "Persona", kn.TOOL_ASK_SCENE} & set(kn.TOOL_ASK_CLOSED_BY)


def test_stop_while_the_tool_answers_opens_no_window():
    """Стоп пришёл, пока тул отвечал: вопрос не прозвучит (эпоха сменилась) - и окна под него нет."""
    library = Library()
    ports = Ports(library, [Answer(Command(actions=(ASK_DELETE,)), "deepseek")])
    engine = _engine(ports)
    ports.during_execute = engine.session.replace_epoch
    _run(engine, "удали из библиотеки трек «Кот и ёж»")
    assert ports.said == [] and tool_ask.pending(engine.session) is None


# ---------------------------------------------------------------------------------------------------------------
# другие слова в окне: к LLM с тулом вопроса в срезе (без круга tool_not_available → widen_for)
# ---------------------------------------------------------------------------------------------------------------

def test_other_words_go_to_llm_with_the_asked_tool_in_the_slice():
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Каких двух?"), "deepseek")])
    agg = _run(engine, "Робот, да, удали оба")
    assert agg.llm_calls == 1 and "music_library" in ports.asked[-1]
    assert library.tracks["t-1"] == "Кот и ёж"
    assert tool_ask.pending(engine.session) is not None, "не ответ - окно ждёт ответа дальше"


def test_without_a_question_these_words_do_not_open_the_library():
    """Причина бага 27.10: в «да, удаляй» нет слов группы music - срез без ``music_library``. Открывает его вопрос."""
    snap = Session("personality").snapshot
    assert "music_library" not in [t.name for t in available_tools(snap, text="да, удаляй")]
    assert "music_library" in [t.name for t in available_tools(snap, text="да, удаляй", asked=("music_library",))]


def test_model_cannot_confirm_by_itself_code_strips_confirm_and_the_tool_asks_again():
    """Модель сама позвала тот же вызов с ``confirm`` (ответ не по грамматике): код снимает ``confirm`` от модели
    (``turn.unconfirmed_by_model``, ревью #4525), трек остаётся, тул спрашивает снова - необратимое подтверждает только
    человек. Раньше этот тест требовал обратного (удаление по слову модели) - это и был обход."""
    confirm = ToolCall("music_library", {"action": "delete", "track_id": "t-1", "confirm": True})
    engine, ports, library = _asked_to_delete([Answer(Command(actions=(confirm,)), "deepseek")])
    _run(engine, "удаляй его раз решили")
    assert DELETED not in [text for text, _ in ports.said]
    assert "t-1" in library.tracks
    asked = tool_ask.pending(engine.session)
    assert asked is not None and asked.args["track_id"] == "t-1" and "confirm" not in asked.args


def test_new_session_drops_the_question():
    engine, ports, library = _asked_to_delete()
    engine.session.reset()
    assert tool_ask.pending(engine.session) is None


# ---------------------------------------------------------------------------------------------------------------
# грамматика ответа и знание в одном месте
# ---------------------------------------------------------------------------------------------------------------

QUESTION_RULE = kn.TOOL_QUESTIONS[("music_library", "needs_confirmation")]


@pytest.mark.parametrize("text, verdict", [
    ("да", True), ("Робот, да, удаляй", True), ("удаляй эту песню", True), ("да, давай, удаляй", True),
    ("да, удаляй трек", True), ("ага", True), ("угу", True), ("подтверждаю", True), ("да, уверен", True),
    ("нет", False), ("не надо", False), ("нет, не удаляй", False), ("отмена", False), ("да, но не эту", False),
    ("не уверен", False),
    ("да, удали все", None), ("удали два", None), ("да, удали оба", None), ("да, но потом", None), ("стой", None),
    ("хватит", None), ("", None), ("робот", None), ("эту песню", None), ("включи музыку", None),
])
def test_answer_grammar_covers_the_whole_phrase(text, verdict):
    assert tool_ask.answer(text, QUESTION_RULE) is verdict


@pytest.mark.parametrize("text", ["ладно", "ну ладно", "да ладно", "ок", "окей", "хорошо", "конечно", "точно",
                                  "давай", "ну давай"])
def test_neutral_agreement_does_not_confirm_an_irreversible_delete(text):
    """Ревью PR #4100: «ладно», «ок», «хорошо», «конечно», «точно», «давай» поодиночке удаляли трек. Это не явное
    «да» на «Удалить?» («ну ладно» - часто «забудь»): не ответ, решает LLM."""
    assert tool_ask.answer(text, QUESTION_RULE) is None


@pytest.mark.parametrize("text", ["ладно", "ок", "хорошо", "давай"])
def test_neutral_agreement_in_the_window_deletes_nothing_by_code(text):
    engine, ports, library = _asked_to_delete([Answer(Command(speech="Так удалить или нет?"), "deepseek")])
    agg = _run(engine, text)
    assert library.tracks["t-1"] == "Кот и ёж" and _confirmed(ports) == [] and agg.llm_calls == 1


def test_answer_words_do_not_swallow_stop_and_do_not_overlap():
    words = set(kn.TOOL_ANSWER_YES) | set(kn.TOOL_ANSWER_NO) | set(kn.TOOL_ANSWER_FILLER)
    assert not words & set(kn.STOP_WORDS), "стоп при открытом вопросе остаётся стопом Tier-1"
    assert not set(kn.TOOL_ANSWER_YES) & set(kn.TOOL_ANSWER_NO)
    assert not set(kn.TOOL_ANSWER_YES) & {"ладно", "ок", "окей", "хорошо", "конечно", "точно", "давай"}


@pytest.mark.parametrize("key", list(kn.TOOL_QUESTIONS))
def test_every_tool_question_speaks_its_own_phrase_and_has_a_decline(key):
    """Вопрос говорится ключом причины (не общим «не вышло»), отказ - своей фразой каталога; кадр окна - сцена
    сессии."""
    tool, reason = key
    result = ActionResult("t1/0", 0, "personality", tool, kn.call_class(tool, ASK_DELETE.args), "rejected", reason,
                          dict(ASK_DELETE.args))
    assert phrase_key(result).endswith(f".{reason}")
    assert kn.TOOL_QUESTIONS[key].declined in phrases.catalog()
    assert kn.TOOL_ASK_SCENE in kn.SCENE_KINDS and kn.TOOL_ASK_SCENE not in kn.ASK_SCENES
    assert 0 < kn.TOOL_ASK_TTL_S
