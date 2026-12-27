"""Песня и слова в одной просьбе: сначала слова, потом песня (rob_box_project#5542).

Живой ход 24.12.2026 09:23:56Z: «робот спой хором лэтэт сноу и поздравь всех с наступающим новым годом». Заказ кодом
отправил всю реплику в ``request_music``: хор спел, поздравления не было.
"""

import asyncio
from dataclasses import replace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import BACKLOG_PICKUP, VOICE, Addressed
from rob_box_dialog.command import Command, Expression, Performance, ToolCall
from rob_box_dialog.deadline import ProviderFailed, TurnDeadline
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.second_ask import SongAndWords, song_and_words
from rob_box_dialog.session import Session, SessionSnapshot, SpeakerRef
from rob_box_dialog.turn import (Answer, TurnEngine, _Turn, command_form, foreign_names, foreign_nicknames,
                                 words_then_song)
from rob_box_dialog.turn_log import PERFORM_STARTED, TurnLog

HEARD = "робот спой хором лэтэт сноу и поздравь всех с наступающим новым годом"  # так STT отдал реплику
SONG, WORDS = "робот спой хором лэтэт сноу", "поздравь всех с наступающим новым годом"
GREETING = "С наступающим Новым годом, друзья!"
SAID = "Пою хором «Let It Snow»."
ORDER = ("request_music", {"intent": "melody", "text": SONG})


# --- разбор реплики ---


@pytest.mark.parametrize("text, song, words", [
    (HEARD, SONG, WORDS),
    ("Робот, спой хором «Let It Snow», а потом поздравь всех с Новым годом!",
     "Робот, спой хором «Let It Snow»", "поздравь всех с Новым годом!"),
    ("спой хором джингл белс поздравь всех с новым годом", "спой хором джингл белс", "поздравь всех с новым годом"),
    ("поздравь всех с новым годом и спой хором джингл белс", "спой хором джингл белс", "поздравь всех с новым годом"),
    ("Поздравь всех с Новым годом. Спой хором Джингл Белс", "Спой хором Джингл Белс", "Поздравь всех с Новым годом."),
    ("робот перед песней поздравь всех и спой хором калинку", "спой хором калинку", "робот перед песней поздравь всех"),
    ("можешь спеть хором калинку и поздравить всех", "можешь спеть хором калинку", "поздравить всех"),
    ("сыграй калинку и спой ее и поздравь всех", "сыграй калинку и спой ее", "поздравь всех"),
    ("спой-ка хором катюшу да скажи тост", "спой-ка хором катюшу", "скажи тост"),
    ("спой хором катюшу и расскажи кто ее написал", "спой хором катюшу", "расскажи кто ее написал"),
    ("расскажи когда ее написали и спой хором катюшу", "спой хором катюшу", "расскажи когда ее написали"),
    ("спой хором яблони и груши и поздравь всех", "спой хором яблони и груши", "поздравь всех"),
    ("спой хором калинку а в конце поздравь всех", "спой хором калинку", "поздравь всех"),
    ("спой хором калинку, а как закончишь, поздравь всех", "спой хором калинку", "поздравь всех"),
    ("спой хором если б я был султан и поздравь всех", "спой хором если б я был султан", "поздравь всех"),
    ("пожелай всем удачи и сыграй имперский марш", "сыграй имперский марш", "пожелай всем удачи"),
])
def test_two_requests_are_told_apart(text, song, words):
    assert song_and_words(text) == SongAndWords(song, words)


@pytest.mark.parametrize("text", [
    "спой хором пожелай мне удачи в бою",  # глагол - из названия
    "спой хором скажи зачем",
    "пригласи всех спеть хором калинку",  # петь зовут людей
    "спой песню и поздравь в ней машу",  # слова просят внутри песни
    "спой хором калинку и скажи",  # что сказать - не сказано
    "спой хором калинку и не рассказывай анекдот",
    "спой хором калинку и поздравь всех и сыграй катюшу",  # песен две
    "расскажи сказку и спой хором калинку",  # выступление и песню соединяет модель
    "езжай на кухню скажи всем привет и спой хором калинку",  # поездка - вереница
    "спой хором нирвану и включи мигалку",
    "сыграй калинку и спой ее",
    "поздравь всех с новым годом",
    "спой хором калинку",
    "",
])
def test_one_request_stays_one(text):
    assert song_and_words(text) is None


@pytest.mark.parametrize("text", [
    "если Маша там, поздравь её и спой хором калинку",
    "глянь, там ли Маша; если там — поздравь её и спой хором калинку",
    "спой хором калинку и если маша там поздравь ее",
    "спой хором калинку и поздравь машу если она там",
    "когда маша придет поздравь ее и спой хором калинку",
])
def test_a_request_with_a_condition_goes_to_the_model(text):
    """Условие проверяет модель, а половины реплики исполнились бы сразу и обе."""
    assert song_and_words(text) is None


def _snap(speaker=None) -> SessionSnapshot:
    return SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0, owners=OWNERS, speaker=speaker)


def _words_turn(whole=HEARD, words=WORDS) -> _Turn:
    turn = _Turn("t1", 0, words, VOICE, deadline=None)
    turn.part_note = kn.SONG_NOTE.format(text=whole)
    return turn


def test_a_word_of_greeting_needs_speech():
    """«Поздравь всех» не «скажи»: без признака ход принял бы одну мигалку, и поздравления снова нет."""
    assert not command_form(_Turn("t1", 0, WORDS, VOICE, deadline=None), _snap()).needs_speech
    assert command_form(_words_turn(), _snap()).needs_speech


def test_a_name_from_the_song_part_is_not_foreign():
    """«Спой … для Ивана и поздравь его»: имя назвал сам человек, хотя в части со словами его нет."""
    log = TurnLog()
    log.begin("t0", 0, "привет", "Иван")
    turn = _words_turn("спой хором калинку для Ивана и поздравь его", "поздравь его")
    stranger = _snap(SpeakerRef())
    greets = Command(speech="Иван, с праздником!")
    assert foreign_names(log.window(), turn, greets, stranger) == frozenset()
    turn.part_note = ""
    assert foreign_names(log.window(), turn, greets, stranger)


def test_a_nickname_from_the_song_part_is_not_foreign():
    turn = _words_turn("спой хором калинку, Кулибин просит, и поздравь его", "поздравь его")
    turn.nicknames = ("Кулибин",)
    assert foreign_nicknames(turn, _snap(SpeakerRef())) == frozenset()
    turn.part_note = ""
    assert foreign_nicknames(turn, _snap(SpeakerRef()))


# --- ход целиком ---


class _Ports:
    """Порты с лентой: что и в каком порядке ушло модели и владельцам. ``speaks`` - что делает владелец речи с
    отданной репликой; по умолчанию она звучит и сразу кончается."""

    def __init__(self, *answers, speaks=None):
        self.answers, self.speaks, self.engine = list(answers), speaks, None
        self.tape, self.asked, self.executed, self.said, self.stages = [], [], [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.tape.append("ask")
        self.asked.append(messages[-1]["content"])
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def execute(self, actions, snapshot, turn_id):
        self.tape += [call.tool for call in actions]
        self.executed += [(call.tool, dict(call.args)) for call in actions]
        return [
            ActionResult(f"{turn_id}/{at}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                         "done", None, {"source_message": SAID})
            for at, call in enumerate(actions)
        ]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        self.tape.append("say")
        speech_id = f"sp{len(self.said)}"
        (self.speaks or self.at_once)(speech_id, text)
        return speech_id

    def at_once(self, speech_id, text):
        self.sounds(speech_id, text, 0.0)

    def sounds(self, speech_id, text, seconds):
        loop = asyncio.get_running_loop()
        loop.call_soon(self.engine.speech_started, speech_id)
        loop.call_later(seconds, self.over, speech_id, text)

    def over(self, speech_id, text):
        self.tape.append("heard")
        self.engine.speech_ended(speech_id, len(text))

    def stage(self, turn_id, epoch, stage, status, reason="", expression=None, **_counts):
        self.stages.append((stage, expression))
        self.tape.append(f"stage:{stage}")

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        self.tape.append("perform")
        self.performer = turn_id
        return {"status": "pending"}

    def order(self, *kinds):
        """Лента без остального: порядок названных событий."""
        return [event for event in self.tape if event in kinds]


def _engine(ports, agent="personality", route="live:song"):
    """Путь пения решает хост; пение он узнаёт по слову, остальное - обычный ход."""
    ports.engine = TurnEngine(Session(agent, owners=OWNERS), ports, system_prompt="Ты робот.",
                              sing=lambda text, *_: route if {"спой", "сыграй"} & set(text.split()) else "")
    return ports.engine


def _run(ports, text=HEARD, agent="personality", route="live:song", source=VOICE, **addressed):
    return asyncio.run(_engine(ports, agent, route).run(Addressed(text, source, **addressed)))


def _greets(**command):
    return Answer(Command(speech=GREETING, **command), "deepseek")


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch):
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)


@pytest.mark.parametrize("text, song", [
    (HEARD, SONG),
    (f"робот {WORDS} и спой хором лэтэт сноу", "спой хором лэтэт сноу"),
])
def test_the_words_go_first_and_the_song_after_them(text, song):
    """До правки: модель не звали вовсе, в ``request_music`` уходила вся реплика."""
    ports = _Ports(_greets(), speaks=lambda *speech: ports.sounds(*speech, 0.15))
    done = _run(ports, text)
    assert ports.order("ask", "say", "heard", "request_music")[:5] == ["ask", "say", "heard", "request_music", "say"]
    assert ports.executed == [("request_music", {"intent": "melody", "text": song})]
    assert ports.said == [GREETING, SAID]
    assert (done.stage, done.status, done.llm_calls) == ("done", "finished", 1)


def test_the_model_is_told_that_the_song_is_not_its_part():
    ports = _Ports(_greets())
    _run(ports)
    assert ports.asked[0].endswith(WORDS + kn.SONG_NOTE.format(text=HEARD))


def test_the_face_of_the_words_is_shown_with_them():
    """Мутация: убрать показ из ``say_words`` - робот улыбнулся бы, когда уже играет песня."""
    ports = _Ports(_greets(expression=Expression(emotion="happy")))
    _run(ports)
    faces = [face.emotion if face else None for stage, face in ports.stages if stage == "done"]
    assert faces[0] == "happy" and "happy" not in faces[1:]
    assert ports.tape.index("stage:done") < ports.tape.index("request_music")


def test_a_known_piece_beside_words_is_ordered_too():
    ports = _Ports(_greets())
    _run(ports, "сыграй калинку и поздравь всех", route=f"{kn.PLAY_ROUTE}:named")
    assert ports.executed == [("request_music", {"intent": "melody", "text": "сыграй калинку"})]
    assert ports.said == [GREETING, SAID]


def test_a_song_the_model_makes_stays_one_request():
    """Живую песню собирает модель (``perform``) - со словами она соединит её сама."""
    text = "спой про кота и поздравь всех"
    ports = _Ports(Answer(Command(perform=Performance("song", ("Жил-был кот", "Всех поздравляет он"))), "deepseek"))
    _run(ports, text)
    assert ports.asked[0].endswith(text) and ports.order("perform", "request_music") == ["perform"]


def test_a_failed_provider_does_not_take_the_song_away():
    """Слова сказать нечем - песне модель не нужна; итог хода отказ помнит."""
    ports = _Ports(ProviderFailed("deepseek", RuntimeError("503")))
    done = _run(ports)
    assert ports.executed == [ORDER]
    assert ports.said[-1] == SAID and len(ports.said) == 2
    assert (done.status, done.reason) == ("failed", "provider")


def test_the_song_ordered_by_the_model_is_not_ordered_twice():
    """Свои слова заказа у модели: одинаковый вызов ход и так второй раз не исполнит. Лицо - один раз."""
    own = ("request_music", {"intent": "melody", "text": "let it snow"})
    ports = _Ports(_greets(actions=(ToolCall(*own),), expression=Expression(emotion="happy")))
    _run(ports)
    assert ports.executed == [own]
    assert [face.emotion if face else None for _stage, face in ports.stages].count("happy") == 1


def test_the_time_beside_a_song_is_told_by_code_too():
    """«Скажи, сколько времени» рядом с песней: обе просьбы исполняет код (``clock_ask``), модель не зовётся."""
    class Clock(_Ports):
        async def execute(self, actions, snapshot, turn_id):
            results = await super().execute(actions, snapshot, turn_id)
            return [replace(result, data={"formatted_time": "семнадцать пять"}) if result.tool == "get_current_time"
                    else result for result in results]

    ports = Clock()
    done = _run(ports, "сыграй калинку и скажи сколько времени", route=f"{kn.PLAY_ROUTE}:named")
    assert ports.order("ask", "get_current_time", "request_music") == ["get_current_time", "request_music"]
    assert ports.said == ["Сейчас семнадцать пять.", SAID] and done.status == "finished"


def test_what_was_read_for_the_words_is_not_owed_after_the_song():
    """«Скажи, сколько времени в Токио» - время модель прочла и сказала; заказ песни без слов - не ответ без слов."""
    ports = _Ports(Answer(Command(actions=(ToolCall("get_current_time", {}),)), "deepseek"),
                   Answer(Command(speech="Сейчас пять вечера."), "deepseek"))
    done = _run(ports, "сыграй калинку и скажи сколько времени в токио", route=f"{kn.PLAY_ROUTE}:named")
    assert ports.order("ask", "get_current_time", "request_music") == [
        "ask", "get_current_time", "ask", "request_music"]
    assert ports.said == ["Сейчас пять вечера.", SAID] and done.status == "finished"


def test_the_turn_keeps_the_whole_request_and_all_it_said():
    """Окно и «повтори» видят реплику целиком и всё сказанное, а не последнюю половину."""
    ports = _Ports(_greets())

    async def scenario():
        engine = _engine(ports)
        turn = _Turn("t1", 0, HEARD, VOICE, deadline=TurnDeadline(60))
        engine.log.begin("t1", 0, HEARD)
        assert await words_then_song(engine, turn, engine.session.snapshot)
        return turn

    turn = asyncio.run(scenario())
    assert (turn.text, turn.heard, turn.part_note) == (HEARD, (), "")
    assert turn.said == ["sp1", "sp2"] and ports.said == [GREETING, SAID]


# --- ожидание слов ---


async def _until(turn, seen):
    """Ждать события хода; ход кончился раньше - ждать нечего."""
    while not seen():
        assert not turn.done(), "ход кончился без этого события"
        await asyncio.sleep(0.01)


def _stopped(ports, break_off):
    """Ход, который прервали, пока звучат слова; ``break_off(engine, ход)`` - чем."""
    async def scenario():
        engine = _engine(ports)
        turn = asyncio.ensure_future(engine.run(Addressed(HEARD, VOICE)))
        await _until(turn, lambda: {"say", "perform"} & set(ports.tape))
        await break_off(engine, turn)
        return await asyncio.wait_for(turn, 2)

    return asyncio.run(scenario())


async def _enough(engine, _turn):
    await engine.run(Addressed("хватит", VOICE))


@pytest.mark.parametrize("answer", [
    Command(speech=GREETING),
    Command(perform=Performance("poem", ("С Новым годом, друзья!", "С новым счастьем!"))),
])
def test_a_stop_during_the_words_cancels_the_song(answer):
    """Конец речи и стихов здесь не приходит: ждёт ход именно стопа."""
    ports = _Ports(Answer(answer, "deepseek"), speaks=lambda *speech: None)
    done = _stopped(ports, _enough)
    assert ports.executed == [] and SAID not in ports.said
    assert (done.status, done.reason) == ("cancelled", "stale_epoch")


def test_a_cancelled_turn_orders_no_song():
    ports = _Ports(_greets(), speaks=lambda *speech: None)

    async def cancel(_engine, turn):
        turn.cancel()

    with pytest.raises(asyncio.CancelledError):
        _stopped(ports, cancel)
    assert ports.executed == [] and SAID not in ports.said


def test_a_lost_end_of_the_speech_does_not_hold_the_song(monkeypatch):
    monkeypatch.setattr(kn, "STOP_SPEECH_START_WAIT_S", 0.05)
    ports = _Ports(_greets(), speaks=lambda *speech: None)
    _run(ports)
    assert ports.executed == [ORDER]


def test_in_a_chat_the_song_does_not_wait():
    """Реплика чата не звучит, событий речи о ней нет."""
    ports = _Ports(_greets(), speaks=lambda *speech: None)
    _run(ports, agent="telegram")
    assert ports.order("ask", "request_music") == ["ask", "request_music"]


def test_the_song_waits_for_the_end_of_a_performance():
    """«Поздравь всех» модель исполнила стихами: песня - после них, а не поверх."""
    verses = Performance("poem", ("С Новым годом, друзья!", "С новым счастьем!"))
    ports = _Ports(Answer(Command(perform=verses), "deepseek"))

    async def scenario():
        engine = _engine(ports)
        turn = asyncio.ensure_future(engine.run(Addressed(HEARD, VOICE)))
        await _until(turn, lambda: "perform" in ports.tape)
        await asyncio.sleep(0.05)
        assert ports.executed == [], "стихи ещё звучат"
        ports.tape.append("performed")
        engine.log.performance_ended(ports.performer, "done", 2)
        await turn

    asyncio.run(scenario())
    assert ports.order("perform", "performed", "request_music") == ["perform", "performed", "request_music"]


def test_a_lost_end_of_a_performance_does_not_hold_the_song(monkeypatch):
    monkeypatch.setattr(kn, "SONG_AFTER_PERFORM_S", 0.05)
    ports = _Ports(Answer(Command(perform=Performance("poem", ("С Новым годом!",))), "deepseek"))
    _run(ports)
    assert ports.executed == [ORDER]


def test_the_performance_of_one_turn():
    log = TurnLog()
    for turn_id in ("t1", "t2"):
        log.begin(turn_id, 0, "прочитай стих")
    log.performed("t1", "poem", PERFORM_STARTED)
    assert log.performing() and log.performing("t1") and not log.performing("t2")
    log.performance_ended("t1", "done", 1)
    assert not log.performing() and not log.performing("t1")


# --- какие ходы делятся ---


def test_a_picked_up_phrase_is_told_apart_when_it_is_the_only_one():
    """Голое «робот» после фразы: слова говорит модель, и автор у них - тот, кто просил."""
    picked = ({"text": HEARD, "who": "Маша"}, {"text": "а потом пойдём обедать", "who": "Петя"})
    ports = _Ports(_greets())
    _run(ports, source=BACKLOG_PICKUP, pickup=True, picked=picked[:1])
    assert ports.executed == [ORDER] and ports.said == [GREETING, SAID]
    assert ports.asked[0].endswith("] " + WORDS + kn.SONG_NOTE.format(text=HEARD)), "перед словами - кто их сказал"

    ports = _Ports(_greets(actions=(ToolCall(*ORDER),)))
    _run(ports, f"{HEARD} а потом пойдём обедать", source=BACKLOG_PICKUP, pickup=True, picked=picked)
    assert kn.SONG_NOTE.format(text=HEARD) not in ports.asked[0]
    assert ports.executed == [ORDER]


@pytest.mark.parametrize("source", [kn.STOP_SOURCE, kn.TASK_SOURCE, kn.REQUEST_SOURCE])
def test_a_turn_of_the_code_is_not_told_apart(source):
    """Текст такого хода - пометка кода, а не слова человека: он весь идёт прежним путём."""
    ports = _Ports(_greets())
    _run(ports, source=source)
    assert GREETING not in ports.said and ORDER not in ports.executed


def test_one_filler_while_the_model_thinks(monkeypatch):
    """Срок промежуточной фразы у слов свой, у песни свой: пока модель думает, она одна."""
    monkeypatch.setattr(kn, "PROGRESS_AFTER_S", 0.05)

    class _Slow(_Ports):
        async def ask(self, messages, tools, timeout_s):
            await asyncio.sleep(0.2)
            return await super().ask(messages, tools, timeout_s)

    ports = _Slow(_greets())
    _run(ports)
    assert ports.said[-2:] == [GREETING, SAID] and len(ports.said) == 3


def test_a_filler_while_the_song_is_on_its_way(monkeypatch):
    """Слова уже сказаны, а песня долго не начинается: тишину закрывает фраза ожидания, как у обычного заказа."""
    monkeypatch.setattr(kn, "PROGRESS_AFTER_S", 0.5)  # на занятой машине и заготовка ответа идёт десятки миллисекунд

    class _LongWay(_Ports):
        async def execute(self, actions, snapshot, turn_id):
            while len(self.said) < 2:  # песня в пути, пока не прозвучит фраза ожидания
                await asyncio.sleep(0.01)
            return await super().execute(actions, snapshot, turn_id)

    ports = _LongWay(_greets())
    _run(ports)
    assert (ports.said[0], ports.said[-1]) == (GREETING, SAID) and len(ports.said) == 3
