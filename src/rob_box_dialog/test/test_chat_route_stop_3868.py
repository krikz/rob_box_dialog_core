"""Чат: маршрут с «Поехали?», стоп движения из другого разговора и озвучки чата (rob_box_project#3868).

ADR-0165 §14.1 (В7): маршрут из Telegram - сначала точки и «Поехали?», едет робот после «да» или кнопки; одна поездка
и маршрут голосом - без вопроса. §9.3: «Робот, стой», сказанное не в этом чате, останавливает и его маршрут: робот
встал, следующий шаг вереницы не поехал, итог ушёл в тот чат, а его ходы и история целы.

LLM нет: ответы модели - заготовки, владельцы - заглушки.
"""

import asyncio
from types import SimpleNamespace

import pytest

from rob_box_core import speech_client
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import HELD, VOICE, Addressed
from rob_box_dialog.chats import ASK_KIND, ChatPorts, ChatTurns, channel_ref
from rob_box_dialog.command import Command, ToolCall, parse
from rob_box_dialog.execute import Executor
from rob_box_dialog.respond import phrase_from_result
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine, cut_chains, settle
from stop_stand import Ports as StopPorts
from stop_stand import engine_for as stop_engine
from stop_stand import trip, words
from test_chat_route_aloud_3868 import ALOUD, HEARD, SLOGAN, TRIP, Host, round_command, until
from test_turn_chain_stop_4403 import POINTS, Ports, answer, deletes

#: Литералы, а не сборка из каталога: ловят дрейф ``phrases/ru.yaml``.
QUESTION = "Маршрут: столовая, потом аудитория 101. Поехали?"
PLAN = "Еду: столовая, аудитория 101. Скажу вслух: «Купите слона!»."
DECLINED = "Хорошо, не еду."
OPERATOR_HOLDS = "Не поеду: оператор занял робота."
TOO_LONG = "Это слишком долго за один раз"

#: Коды события речи от владельца: реплика зазвучала и доиграла.
STARTED, FINISHED = speech_client.KIND_STARTED, 4


def route(*names):
    return tuple(ToolCall(TRIP, {"waypoint": name}) for name in names)


def chat(command, *lines, hold=False):
    """Реплики чата по порядку; после каждой робот доделывает всё, что начал. Озвучки кончаются сами."""

    async def scenario():
        host = Host(command, hold=hold)
        for line in lines:
            if callable(line):
                line(host)
                continue
            await host.ask(line)
            running = asyncio.ensure_future(settle(host.chats.engine(1)))
            while not running.done():
                for ref in host.chats.aloud(1):
                    host.chats.on_speech(speech(FINISHED, ref, seconds=2.0))
                await asyncio.sleep(0.005)
        return host

    return asyncio.run(scenario())


def speech(kind, speech_id, seconds=0.0):
    return SimpleNamespace(kind=kind, speech_id=speech_id, reason="", seconds=seconds, agent="telegram")


# -- «Поехали?» -------------------------------------------------------------------------------------------------------


def test_a_route_from_the_chat_is_asked_before_it_starts():
    host = chat(round_command(), HEARD)
    assert host.sent == [QUESTION] and host.kinds == [ASK_KIND], "под вопросом бот ставит кнопки - по виду сообщения"
    assert host.owners.requests == [] and host.owners.asked == 1


@pytest.mark.parametrize("reply", ["поехали", "Поехали!", "да", "да, поехали", "давай, поехали", "робот, поехали"])
def test_yes_starts_the_same_route_without_the_model(reply):
    host = chat(round_command(), HEARD, reply)
    assert host.went() == ["столовая", "аудитория 101"] and [r.args["text"] for r in host.aloud()] == [SLOGAN, SLOGAN]
    assert host.sent[:2] == [QUESTION, PLAN] and host.kinds[1] == ""
    assert host.owners.asked == 1, "«да» разбирает код"


@pytest.mark.parametrize("reply", ["отмена", "отменить", "нет", "не надо"])
def test_no_keeps_the_robot_where_it_stands(reply):
    host = chat(round_command(), HEARD, reply)
    assert host.sent == [QUESTION, DECLINED]
    assert host.owners.requests == [] and host.owners.asked == 1


def test_other_words_drop_the_question_and_go_to_the_model():
    def told(host):
        host.owners.command = Command(speech="Полтора года.")

    host = chat(round_command(), HEARD, told, "а сколько тебе лет", "поехали")
    assert host.sent[:2] == [QUESTION, "Полтора года."]
    assert host.owners.requests == [] and host.owners.asked == 3, "«поехали» после другой темы - обычная реплика"


@pytest.mark.parametrize("seconds, goes", [(299.0, True), (301.0, False)])
def test_the_question_waits_five_minutes(seconds, goes):
    def later(host):
        host.now += seconds
        host.owners.command = Command(speech="Куда поехали?")

    host = chat(round_command(), HEARD, later, "поехали")
    assert (host.went() == ["столовая", "аудитория 101"]) is goes
    assert (host.sent[1] == "Куда поехали?") is not goes


def test_one_trip_starts_at_once():
    """Просьба с одной поездкой - сама просьба и есть подтверждение."""
    host = chat(Command(actions=(*route("столовая"), ToolCall(ALOUD, {"text": SLOGAN}))), "съезди в столовую и скажи")
    assert host.went() == ["столовая"] and QUESTION not in host.sent and ASK_KIND not in host.kinds


def test_a_route_that_will_not_start_is_not_asked_about():
    """Маршрут длиннее лимита не поедет и после «да»: сразу отказ, без вопроса."""
    names = [f"точка {n}" for n in range(1, 40)]
    host = chat(Command(actions=route(*names)), "объедь всё подряд")
    assert len(host.sent) == 1 and host.sent[0].startswith(TOO_LONG) and host.kinds == [""]
    assert host.owners.requests == []


def test_a_route_by_voice_starts_without_the_question():
    """Маршрут голосом едет без вопроса (#5756, слово владельца 14.12.2026)."""
    ports = Ports([answer(route("столовая", "склад"))])

    async def scenario():
        engine = TurnEngine(Session("personality"), ports, system_prompt="Ты робот.")
        await engine.run(Addressed("Робот, объедь столовую и склад", VOICE))
        await settle(engine)

    asyncio.run(scenario())
    assert ports.batches == [["столовая"], ["склад"]]
    assert not any("Поехали?" in text for text in ports.said)


# -- оператор держит робота --------------------------------------------------------------------------------------------


def test_the_operator_refuses_the_route_once():
    host = chat(round_command(), HEARD, hold=True)
    assert host.sent == [OPERATOR_HOLDS] and host.kinds == [""]
    assert host.owners.requests == []


def test_the_operator_took_the_robot_while_the_chat_was_thinking():
    def taken(host):
        host.hold = True

    host = chat(round_command(), HEARD, taken, "поехали")
    assert host.sent == [QUESTION, OPERATOR_HOLDS] and host.owners.requests == []


@pytest.mark.parametrize("tool", kn.MOTION_TOOLS)
def test_no_motion_reaches_a_robot_the_operator_holds(tool):
    base = Ports([])
    ports = ChatPorts(base, 7, lambda *a, **k: None, hold=lambda: True)
    call = ToolCall(tool, {})
    [result] = asyncio.run(ports.execute([call], Session("telegram").snapshot, "t1"))
    assert (result.status, result.reason) == ("rejected", HELD) and base.batches == []
    assert phrase_from_result(result).text.endswith("оператор занял робота.")


# -- движение остановили не в этом чате (§9.3) ------------------------------------------------------------------------


class Chats:
    """Чаты одного хоста: у каждого свои порты (``test_turn_chain_stop_4403.Ports``: заготовки модели, шаг ``hold``
    ждёт ``gate``). ``sent`` - ``(чат, текст)``."""

    def __init__(self, bases):
        self.bases, self.sent = bases, []
        self.chats = ChatTurns(self._make, ("робот",))

    def _make(self, chat_id):
        ports = ChatPorts(self.bases[chat_id], chat_id, self._send, hold=lambda: False)
        return TurnEngine(Session("telegram", session_id=channel_ref(chat_id)), ports,
                          system_prompt="Ты ассистент в чате.")

    def _send(self, ref, text, speech_id, **extra):
        self.sent.append((ref, text))

    async def ask(self, chat_id, text):
        await self.chats.run(chat_id, self.chats.decide(chat_id, text, 0.0))

    async def drive(self, chat_id, *requests):
        """Просьбы чата до шага, на котором стоит заглушка."""
        for text in requests:
            await self.ask(chat_id, text)
        await self.bases[chat_id].reached.wait()

    async def release(self, *chat_ids):
        for chat_id in chat_ids:
            self.bases[chat_id].gate.set()
            await settle(self.chats.engine(chat_id))

    def texts(self, chat_id):
        return [text for ref, text in self.sent if ref == channel_ref(chat_id)]


def on_the_way(**kwargs):
    """Порты чата, чей маршрут стоит на первой поездке; стоп движения её отменяет."""
    return Ports([answer(route("столовая", "склад", "холл"))], hold=1, **kwargs)


def test_a_stop_said_elsewhere_ends_the_route_of_the_chat():
    async def scenario():
        host = Chats({7: on_the_way(outcome={TRIP: ("rejected", "canceled")})})
        await host.drive(7, "объедь три точки", "поехали")
        session = host.chats.engine(7).session
        before = session.snapshot.epoch
        assert host.chats.cut_chains("стой") == 1
        assert host.chats.cut_chains("стой") == 0, "второе «стой» гасить уже нечего"
        await host.release(7)
        assert session.snapshot.epoch == before, "разговор чата цел: стоп был не его"
        return host

    host = asyncio.run(scenario())
    assert host.bases[7].batches == [["столовая"]]
    assert host.texts(7)[-1] == "Остановился. Не доехал: столовая. Не стал: склад, холл."


def test_the_next_trip_does_not_start_even_if_the_last_one_arrived():
    """«Стой» пришло, когда робот уже доехал: отменять у моторов нечего, но дальше он не едет."""

    async def scenario():
        host = Chats({7: on_the_way()})
        await host.drive(7, "объедь три точки", "поехали")
        host.chats.cut_chains("стой")
        await host.release(7)
        return host

    host = asyncio.run(scenario())
    assert host.bases[7].batches == [["столовая"]]
    assert host.texts(7)[-1] == "Остановился. Доехал: столовая. Не стал: склад, холл."


@pytest.mark.parametrize("chat_id, deleted", [(None, 4), (7, 2)])
def test_work_without_motion_is_cut_only_by_its_own_chat(chat_id, deleted):
    """Удаление точек чужой «стой» не касается; «стоп» в этом же чате гасит и его."""

    async def scenario():
        host = Chats({7: Ports([answer(deletes())], hold=2)})
        await host.drive(7, "удали четыре точки")
        assert host.chats.cut_chains("стоп", chat_id) == (1 if chat_id else 0)
        await host.release(7)
        return host

    host = asyncio.run(scenario())
    assert len(host.bases[7].batches) == deleted
    assert host.texts(7)[-1].startswith("Остановился." if chat_id else "Готово.")
    assert (POINTS[-1] in host.texts(7)[-1]) and ("Не стал" in host.texts(7)[-1]) is bool(chat_id)


def test_the_stop_button_touches_only_its_chat():
    async def scenario():
        host = Chats({7: on_the_way(), 8: on_the_way()})
        await host.drive(7, "объедь три точки", "поехали")
        await host.drive(8, "объедь три точки", "поехали")
        assert host.chats.cut_chains("кнопка", 7) == 1
        assert host.chats.cut_chains("кнопка", 9) == 0, "этот чат ещё не писал"
        await host.release(7, 8)
        return host

    host = asyncio.run(scenario())
    assert host.bases[7].batches == [["столовая"]]
    assert host.bases[8].batches == [["столовая"], ["склад"], ["холл"]]


def test_an_answer_the_chat_waits_for_still_comes():
    """Пока робот едет, человек спросил о другом; «стой» голосом останавливает маршрут, а не разговор."""

    async def scenario():
        base = on_the_way()
        thinking, think = asyncio.Event(), asyncio.Event()

        async def model(messages, tools, timeout_s):
            if base.answers:
                return base.answers.pop(0)
            thinking.set()
            await think.wait()
            return answer((), "Семь вечера.")

        base.ask = model
        host = Chats({7: base})
        await host.drive(7, "объедь три точки", "поехали")
        talk = asyncio.ensure_future(host.ask(7, "а который час"))
        await thinking.wait()
        host.chats.cut_chains("стой")
        think.set()
        await talk
        await host.release(7)
        return host

    host = asyncio.run(scenario())
    assert "Семь вечера." in host.texts(7)


def test_yes_after_a_stop_does_not_drive():
    """«Поехали?» ещё ждёт ответа, а робота остановили: «поехали» после этого - обычная реплика, а не согласие."""

    def stopped(host):
        assert host.chats.cut_chains("стой") == 0
        host.owners.command = Command(speech="Куда поехали?")

    host = chat(round_command(), HEARD, stopped, "поехали")
    assert host.owners.requests == [] and host.sent == [QUESTION, "Куда поехали?"]


# -- ход кода при погашенной веренице ----------------------------------------------------------------------------------


@pytest.fixture
def _no_reply_windows(monkeypatch):
    """После слов на остановке вереница ждёт ответа человека; здесь никто не отвечает."""
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", 0.0)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)


def cut_while_the_model_thinks(ports, ask_number):
    """Маршрут Личности гаснет (мостик, «стоп» из чата), пока модель отвечает на запрос ``ask_number`` (с 1): ответ
    приходит уже после стопа."""

    async def scenario():
        engine = stop_engine(ports)
        original, count = ports.ask, 0

        async def model(messages, tools, timeout_s):
            nonlocal count
            count += 1
            reply = await original(messages, tools, timeout_s)
            if count == ask_number:
                assert cut_chains(engine, "мостик") == 1
            return reply

        ports.ask = model
        await engine.run(Addressed("Робот, загляни в столовую, потом на склад", VOICE))
        await settle(engine)
        return engine

    return asyncio.run(scenario())


def looks_in(*names):
    return Answer(parse({"speech": "Загляну.", "actions": [trip(name, "Глянь, кто там.") for name in names]}), "stub")


@pytest.mark.usefixtures("_no_reply_windows")
def test_the_errand_of_a_cut_route_keeps_silent():
    """Стоп застал робота на остановке: он там думал, что сказать. Слова уже не нужны, следующая точка - тоже."""
    ports = StopPorts([looks_in("столовая", "склад"), words("Здесь никого.")])
    cut_while_the_model_thinks(ports, ask_number=2)
    assert [row[1] for row in ports.log if row[0] == "go"] == ["столовая"]
    said = [row[1] for row in ports.log if row[0] == "say"]
    assert "Здесь никого." not in said and said[-1].startswith("Остановился. Доехал: столовая.")


@pytest.mark.usefixtures("_no_reply_windows")
def test_the_request_does_not_go_on_after_a_stop():
    """Маршрут кончился, модель решает, всё ли сделано, - и тут «стой»: её новая поездка уже не едет."""
    more = Answer(parse({"speech": "Ещё холл.", "actions": [trip("холл")]}), "stub")
    ports = StopPorts([looks_in("столовая", "склад"), words("Никого."), words("Тоже никого."), more])
    cut_while_the_model_thinks(ports, ask_number=4)
    assert [row[1] for row in ports.log if row[0] == "go"] == ["столовая", "склад"]
    assert not any("олл" in row[1] for row in ports.log if row[0] == "say")


# -- озвучки чата: что снимает его «стоп» ------------------------------------------------------------------------------


def test_the_chat_knows_the_words_it_is_saying_aloud():
    async def scenario():
        host = Host(Command(actions=(ToolCall(ALOUD, {"text": SLOGAN}),)))
        assert host.chats.aloud(1) == (), "этот чат ещё не писал"
        await host.ask("скажи вслух: купите слона")
        assert host.chats.aloud(1) == ("sp-1",) and host.chats.aloud(2) == ()
        await host.finished("sp-1")
        assert host.chats.aloud(1) == ()

    asyncio.run(scenario())


def test_the_words_of_a_route_step_are_known_too():
    async def scenario():
        host = Host(round_command())
        await host.ask(HEARD)
        await host.ask("поехали")
        assert await until(lambda: host.owners.executor.expects("sp-1"))
        assert host.chats.aloud(1) == ("sp-1",)
        await host.finished("sp-1")
        assert await until(lambda: host.owners.executor.expects("sp-2"))
        assert host.chats.aloud(1) == ("sp-2",)
        await host.finished("sp-2")
        await settle(host.chats.engine(1))
        assert host.chats.aloud(1) == ()

    asyncio.run(scenario())


def test_words_without_a_name_yet_are_found_among_the_telegram_ones():
    """Озвучка уже у владельца речи, а её ``speech_id`` чат ещё не узнал: тул ждёт начала реплики. Стоп чата снимает
    и реплики агента ``telegram``, которых никто не ждёт; те, что ждёт другой чат, - нет."""

    async def scenario():
        async def silent(request):
            return None

        waiting, other = Executor(silent), Executor(silent)
        chats = ChatTurns(lambda chat_id: None)
        chats.adopt(waiting, 7)
        chats.adopt(other, 8)
        chats.adopt(Executor(silent))  # чат, что себя не назвал (хост старше ядра)
        say = asyncio.ensure_future(
            waiting.run((ToolCall(ALOUD, {"text": SLOGAN}),), Session("telegram").snapshot, "t1"))
        assert await until(lambda: waiting.expects("t1/0")), "запрос у владельца"
        assert chats.aloud(7) == (), "реплик ещё нет"
        chats.on_speech(speech(STARTED, "sp-new"))
        assert chats.aloud(7) == ("sp-new",) and chats.aloud(8) == ()
        chats.on_speech(speech(FINISHED, "sp-new"))
        assert chats.aloud(7) == ()
        say.cancel()

    asyncio.run(scenario())
