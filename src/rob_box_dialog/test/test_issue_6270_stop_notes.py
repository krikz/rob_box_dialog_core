"""Записи кода об остановках маршрута: что люди ответили, а модель не записала (rob_box_project#6270).

Слово владельца (ТГ 14.12.2026 21:29Z): «положить память. Об успешных продажах и кто что говорил и кто хамил». Книжку
маршрута (rob_box_project#5756 шаг 2в) код читает сам на каждой остановке, а вела её только модель. Стенд этажа
23.12.2026: обе покупки не записаны, из тринадцати отказов записаны шесть, и один - раньше, чем человек ответил.
Здесь: при отъезде с остановки код дописывает то, чего модель не записала, - место, что робот предлагал, слова людей и
сколько сделано по цели; повторов записей модели нет, чужие и не разобранные слова в книжку не идут.

LLM нет: ответы модели - заготовки, владельцы - заглушки (``stop_stand``).
"""

import asyncio
from dataclasses import replace

import pytest

from rob_box_dialog import action_chain as ac
from rob_box_dialog import knowledge as kn
from rob_box_dialog import memory, stop_notes
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed, decide_in_session
from rob_box_dialog.backlog import Backlog, Heard
from rob_box_dialog.command import Goal, parse
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.turn import Answer, settle
from robot_wake_fixture import ROBOT_WAKE  # noqa: E402 — тестовый профиль робота
from stop_stand import PASSED, SPEAK, Checked, Ports, engine_for, trip, until, words  # noqa: E402 — стенд рядом

ORDER = "Робот, ты кот Бегемот: продай газеты, езди по этажу и вернись в холл."
SELL = "Предложи газету тем, кто там есть."
PITCH = "Свежая газета! Берёте?"
BYE = "Тогда хорошего дня!"
SAVE = kn.MEMORY_SAVE_TOOL
SASHA = SpeakerRef(person_ref="p-sasha", name="Саша", name_state="confirmed")
#: Окно «открыто, пока человек не ответит»: дольше любого теста, короче зависшего прогона.
OPEN_S = 5.0


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(kn, "STOP_SPEECH_POLL_S", 0.01)
    open_windows(monkeypatch, 0.0)


def open_windows(monkeypatch, seconds):
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_S", seconds)
    monkeypatch.setattr(kn, "STOP_REPLY_WINDOW_AFTER_WORDS_S", seconds)
    monkeypatch.setattr(kn, "STOP_REPLY_STT_LAG_S", 0.0)


class Floor(Ports):
    """Этаж с людьми: на остановке из ``people`` (место → что там говорят по очереди) окно ответа ждёт человека, на
    остальных никто не отвечает."""

    def __init__(self, monkeypatch, answers, people=None, **kwargs):
        super().__init__(answers, **kwargs)
        self.patch, self.people = monkeypatch, dict(people or {})

    async def execute(self, actions, snapshot, turn_id):
        for call in actions:
            if call.tool in kn.CHAIN_TRIP_TOOLS:
                open_windows(self.patch, OPEN_S if call.args.get("waypoint") in self.people else 0.0)
        return await super().execute(actions, snapshot, turn_id)

    def noted(self):
        """Факты записной книжки маршрута по порядку - и записанные моделью, и кодом."""
        return [args["fact"] for tool, args, owner in self.memory if (tool, owner) == (SAVE, kn.ROUTE_NOTES_PERSON)]

    def went(self):
        return [name for kind, name in self.log if kind == "go"]


class JudgedFloor(Checked, Floor):
    """Тот же этаж, а ответы модели проходят проверку моста по форме хода."""


class Events:
    """Писатель событий хода: копит (вид, ход, данные)."""

    def __init__(self):
        self.rows = []

    def write(self, kind, *, turn_id, epoch, agent, text="", data=None):
        self.rows.append((kind, turn_id, dict(data or {})))


def route(*places, goal=None, back="холл"):
    """Маршрут коммивояжёра: остановки с поручением продать, дорога обратно; ``goal`` - сколько продать."""
    raw = {"speech": "Пошёл продавать газеты.", "actions": [trip(p, SELL) for p in places] + [trip(back)]}
    if goal is not None:
        raw[kn.GOAL_FIELD] = {"kind": "sell", "target": goal, "item": "газета"}
    return Answer(parse(raw), "stub")


def sold(text, count):
    """Ответ модели человеку: слова и сколько продано."""
    return Answer(parse({"speech": text, kn.GOAL_DONE_FIELD: count}), "stub")


def saving(fact, speech=BYE, count=None):
    """Ответ модели, которая записала факт сама."""
    raw = {"speech": speech, "actions": [{"tool": SAVE, "args": {"fact": fact}}]}
    if count is not None:
        raw[kn.GOAL_DONE_FIELD] = count
    return Answer(parse(raw), "stub")


def silent(reason):
    return Answer(parse({"passed": reason}), "stub")


def note(place, *said, done=""):
    """Запись кода: место, поручение, слова людей и сделанное."""
    return f"{place}: на «{SELL}» ответили: {', '.join(f'«{text}»' for text in said)}{done}"


def waiting(engine):
    """Робот на остановке ждёт ответа: окно открыто."""
    return engine.session.snapshot.top(kn.STOP_TALK_SCENE) is not None


def hear(engine, text):
    """Фраза с микрофона так, как её решает хост: адресация по снимку сессии (вейк, окно ответа)."""
    heard = Heard(text=text, t=engine.session.now(), utterance_id=f"u{abs(hash(text)) % 1000}")
    return decide_in_session(heard, Backlog(), ROBOT_WAKE, engine.session.snapshot)


async def talk(engine, ports):
    """Люди этажа говорят своё, каждый - когда робот ждёт ответа; после последних слов остановки там молчат."""
    for replies in ports.people.values():
        for left, text in zip(range(len(replies) - 1, -1, -1), replies):
            assert await until(lambda: waiting(engine)), f"робот не ждал ответа «{text}»"
            decision = hear(engine, text)
            if not left:
                open_windows(ports.patch, 0.0)
            await engine.run(decision)


async def ride(ports, session=None, events=None, order=ORDER):
    """Маршрут с начала до конца со всеми разговорами."""
    engine = engine_for(ports, session, events)
    await engine.run(Addressed(order, VOICE))
    await talk(engine, ports)
    await asyncio.wait_for(settle(engine), OPEN_S + 3.0)
    return engine


def drive(ports, session=None, events=None, order=ORDER):
    return asyncio.run(ride(ports, session, events, order))


# --- что пишет код ----------------------------------------------------------------------------------------------------


def test_the_answer_the_model_did_not_write_is_written_by_the_code(monkeypatch):
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH), words(BYE)], {"столовая": ["Нет, спасибо."]})
    drive(ports)
    assert ports.memory[-1] == (SAVE, {"fact": note("столовая", "Нет, спасибо."), "category": "general"},
                                kn.ROUTE_NOTES_PERSON)
    assert ports.noted() == [note("столовая", "Нет, спасибо.")], "одна запись на остановку, у дороги обратно - ни одной"
    assert ports.went() == ["столовая", "холл"]


def test_a_sale_is_written_with_how_many_were_sold(monkeypatch):
    ports = Floor(monkeypatch, [route("столовая", goal=2), words(PITCH), sold("Две - пожалуйста!", 2)],
                  {"столовая": ["Давайте две."]})
    drive(ports)
    assert ports.noted() == [note("столовая", "Давайте две.", done="; продано 2 (газета)")]


def test_each_stop_is_written_with_its_own_words_and_its_own_count(monkeypatch):
    ports = Floor(monkeypatch, [route("столовая", "деканат", "кафедра", goal=3), words(PITCH), sold("Держите!", 1),
                                words(PITCH), words(BYE), words(PITCH), words("Недорого!"), sold("Пожалуйста!", 2)],
                  {"столовая": ["Возьму одну."], "деканат": ["Некогда."], "кафедра": ["Почём?", "Тогда две."]})
    drive(ports)
    assert ports.noted() == [note("столовая", "Возьму одну.", done="; продано 1 (газета)"), note("деканат", "Некогда."),
                             note("кафедра", "Почём?", "Тогда две.", done="; продано 2 (газета)")]


@pytest.mark.parametrize("answers, people, done", [
    ([words("Держите!"), words(BYE)], ["Давайте одну, беру", "Спасибо, до свидания"], 1),
    ([sold("Держите!", 1), sold(BYE, 1)], ["Давайте одну, беру", "Спасибо, до свидания"], 1),
    ([words("Держите!"), words("И вторая ваша!")], ["Возьму одну", "А знаете, давайте ещё одну для коллеги"], 2),
    ([words("Держите!"), sold(BYE, 1)], ["Ой, какая прелесть", "Спасибо, до свидания"], 1),
    ([silent("not_addressed")], ["Возьму одну"], 0), ([words(BYE)], ["Робот, возьму две"], 2),
])
def test_clear_words_are_counted_whatever_the_model_marked(monkeypatch, answers, people, done):
    """Сухой стенд 27.12.2026: «Давайте одну, беру» модель отметила 6 раз из 16, а прощание того, кто купил, - 8 из 16.
    Ясные слова считает код, остальное - по отметке; сказано не роботу - не продажа."""
    ports = Floor(monkeypatch, [route("столовая", goal=3), words(PITCH), *answers, PASSED], {"столовая": people})
    drive(ports)
    assert [text for kind, text in ports.log if kind == "say"][-1].endswith(f"Продано {done} из 3.")


@pytest.mark.parametrize("people, done", [(["Нормально, работаем", "Спасибо, пока"], 1), ([], 0)])
def test_asked_are_those_who_answered_and_not_the_question(monkeypatch, people, done):
    """Опрос («опроси троих»): за сам вопрос модель отмечает опрошенного (3 приезда из 16, сухой стенд 27.12.2026)."""
    asking = parse({"actions": [trip("столовая", "спроси, как дела"), trip("холл")],
                    kn.GOAL_FIELD: {"kind": "ask", "target": 3}})
    answers = [Answer(asking, "stub"), sold("Как у вас дела?", 1), *[words(BYE)] * len(people), PASSED]
    ports = JudgedFloor(monkeypatch, answers, {"столовая": people} if people else {})
    drive(ports, order="Робот, поезжай в столовую и опроси троих, как у них дела")
    assert [text for kind, text in ports.log if kind == "say"][-1].endswith(f"Опрошено {done} из 3.")


def test_model_sees_what_is_already_counted_at_this_stop(monkeypatch):
    ports = Floor(monkeypatch, [route("столовая", "деканат", goal=3), words(PITCH), words("Держите!"), words(BYE), words(PITCH),
                                words(BYE), PASSED],
                  {"столовая": ["Возьму одну", "Спасибо, пока"], "деканат": ["Некогда"]})
    drive(ports)
    asked = [messages[-1]["content"] for messages, _tools in ports.asked]
    here = kn.GOAL_NOTE_HERE.format(here=1)
    assert [here in text for text in asked[1:6]] == [False, False, True, False, False], "в деканате здешних ещё нет"
    assert "сделано 1;" in asked[4]


def test_nobody_answered_and_there_is_nothing_to_write(monkeypatch):
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH)])
    drive(ports)
    assert ports.noted() == [] and ports.went() == ["столовая", "холл"]


def test_the_ready_phrase_of_a_stop_is_quoted_when_there_was_no_brief(monkeypatch):
    """Готовая реплика с вопросом вместо поручения: в записи - она."""
    cmd = parse({"actions": [trip("столовая"), {"tool": SPEAK, "args": {"text": PITCH}}, trip("холл")]})
    ports = Floor(monkeypatch, [Answer(cmd, "stub"), words(BYE)], {"столовая": ["Нет, спасибо."]})
    drive(ports)
    assert ports.noted() == [f"столовая: на «{PITCH}» ответили: «Нет, спасибо.»"]


def test_a_place_without_a_name_has_no_record(monkeypatch):
    """Точка по координатам: имени нет - при следующем приезде такую запись не найти."""
    cmd = parse({"actions": [{"tool": "navigate_to_coordinates", "args": {"x": 1.0, "y": 2.0},
                              kn.STOP_BRIEF_FIELD: SELL}, trip("холл")]})
    ports = Floor(monkeypatch, [Answer(cmd, "stub"), words(PITCH), words(BYE)], {None: ["Нет, спасибо."]})
    drive(ports)
    assert ports.memory == []


# --- запись модели: повторов нет --------------------------------------------------------------------------------------


def test_the_record_of_the_model_is_not_repeated(monkeypatch):
    fact = "столовая: Галина взяла одну газету"
    ports = Floor(monkeypatch, [route("столовая", goal=1), words(PITCH), saving(fact, "Держите!", 1)],
                  {"столовая": ["Возьму одну."]})
    drive(ports)
    assert ports.noted() == [fact]


def test_only_what_was_said_and_sold_after_the_record_of_the_model_is_added(monkeypatch):
    fact = "столовая: Галина взяла одну газету"
    ports = Floor(monkeypatch, [route("столовая", goal=3), words(PITCH), saving(fact, "Держите! Ещё?", 1),
                                sold("Пожалуйста!", 2)],
                  {"столовая": ["Возьму одну.", "И ещё две."]})
    drive(ports)
    assert ports.noted() == [fact, note("столовая", "И ещё две.", done="; продано 2 (газета)")]


def test_the_record_made_before_anyone_answered_does_not_count(monkeypatch):
    """Стенд 23.12.2026, аудитория 201: модель записала отказ в ходе приезда, до слов человека. Слова пишет код."""
    early = "столовая: газету не взяли"
    ports = Floor(monkeypatch, [route("столовая"), saving(early, PITCH), words(BYE)], {"столовая": ["Давайте!"]})
    drive(ports)
    assert ports.noted() == [early, note("столовая", "Давайте!")]


class Refusing(Floor):
    """Память отказывает в первых ``refusals`` записях."""

    refusals = 1

    def remember(self, call, snapshot, ref, cls):
        out = super().remember(call, snapshot, ref, cls)
        if call.tool == SAVE and self.refusals:
            self.refusals -= 1
            return replace(out, status="failed", reason="db_locked", data={})
        return out


def test_the_record_the_memory_refused_the_model_is_written_by_the_code(monkeypatch):
    fact = "столовая: отказались"
    ports = Refusing(monkeypatch, [route("столовая"), words(PITCH), saving(fact), PASSED], {"столовая": ["Нет."]})
    drive(ports)
    assert ports.noted() == [fact, note("столовая", "Нет.")], "первая запись не легла - вторую сделал код"


def test_words_with_the_name_of_the_robot_go_to_the_notebook_whoever_the_model_wrote_about(monkeypatch):
    """«Робот, …» на остановке - обычный ход: факт модели лёг собеседнику сессии, в книжке маршрута его нет."""
    session = Session("personality")
    session.set_speaker(SASHA)
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH), saving("Саша не читает газет")],
                  {"столовая": ["Робот, я газет не читаю."]})
    drive(ports, session)
    assert [row for row in ports.memory if row[0] == SAVE][0][2] == "p-sasha"
    assert ports.noted() == [note("столовая", "я газет не читаю.")]


# --- чего в книжке быть не должно -------------------------------------------------------------------------------------


@pytest.mark.parametrize("reason, kept", [("not_addressed", False), ("unclear", False), ("nothing_to_say", True)])
def test_words_not_for_the_robot_are_not_written(monkeypatch, reason, kept):
    """Сказано не роботу или не разобрать - не ответ. На «Нет, спасибо.» добавить нечего - а ответ это по делу."""
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH), silent(reason)], {"столовая": ["Нет, спасибо."]})
    drive(ports)
    assert ports.noted() == ([note("столовая", "Нет, спасибо.")] if kept else [])


def test_a_message_from_the_chat_is_not_an_answer_at_the_stop(monkeypatch):
    async def main():
        ports = Floor(monkeypatch, [route("столовая"), words(PITCH), words("Пока ни одной."), words(BYE)],
                      {"столовая": ["Нет, спасибо."]})
        engine = engine_for(ports)
        await engine.run(Addressed(ORDER, VOICE))
        assert await until(lambda: waiting(engine))
        await engine.run(Addressed("Как продажи?", SOURCE_TELEGRAM))
        await talk(engine, ports)
        await asyncio.wait_for(settle(engine), OPEN_S)
        return ports

    assert asyncio.run(main()).noted() == [note("столовая", "Нет, спасибо.")]


class Road(Floor):
    """Дорога к ``far`` длится, пока тест не отпустит ``arrive``; над репликой ``slow`` модель думает до ``thought``."""

    def __init__(self, *args, far, slow="", **kwargs):
        super().__init__(*args, **kwargs)
        self.far, self.slow, self.arrive, self.thought = far, slow, asyncio.Event(), asyncio.Event()

    async def execute(self, actions, snapshot, turn_id):
        if any(call.args.get("waypoint") == self.far for call in actions):
            self.log.append(("road", self.far))
            await self.arrive.wait()
        return await super().execute(actions, snapshot, turn_id)

    async def ask(self, messages, tools, timeout_s):
        answer = await super().ask(messages, tools, timeout_s)
        if self.slow and messages[-1]["content"].endswith(self.slow):
            await self.thought.wait()
        return answer


def test_words_said_on_the_road_are_not_written_to_the_next_stop(monkeypatch):
    async def main():
        ports = Road(monkeypatch, [route("столовая"), words("Полдень."), words(PITCH), words(BYE)],
                     {"столовая": ["Нет, спасибо."]}, far="столовая")
        engine = engine_for(ports)
        await engine.run(Addressed(ORDER, VOICE))
        assert await until(lambda: ("road", "столовая") in ports.log)
        await engine.run(Addressed("который час?", VOICE))
        ports.arrive.set()
        await talk(engine, ports)
        await asyncio.wait_for(settle(engine), OPEN_S)
        return ports

    assert asyncio.run(main()).noted() == [note("столовая", "Нет, спасибо.")]


def test_words_said_on_the_road_are_not_written_even_if_the_model_answers_at_the_stop(monkeypatch):
    """Спросили в дороге, модель ответила уже после приезда: сказано всё равно в дороге."""
    question = "сколько тебе лет?"

    async def main():
        ports = Road(monkeypatch, [route("столовая"), words("Полдень."), words(PITCH)], far="столовая", slow=question)
        engine = engine_for(ports)
        await engine.run(Addressed(ORDER, VOICE))
        assert await until(lambda: ("road", "столовая") in ports.log)
        asked = asyncio.ensure_future(engine.run(Addressed(question, VOICE)))
        assert await until(lambda: len(ports.asked) == 2)
        ports.arrive.set()
        assert await until(lambda: ("say", PITCH) in ports.log), "робот приехал и говорит, а ход ещё идёт"
        ports.thought.set()
        await asked
        await asyncio.wait_for(settle(engine), OPEN_S)
        return ports

    ports = asyncio.run(main())
    assert ("say", "Полдень.") in ports.log and ports.noted() == []


def test_the_stop_command_is_not_an_answer_and_what_was_said_before_it_is_kept(monkeypatch):
    """«Стоп» на остановке: маршрут кончен, команда в книжку не идёт, а услышанное до неё - идёт."""
    async def main():
        ports = Floor(monkeypatch, [route("столовая"), words(PITCH), words("Рубль! Берёте?")],
                      {"столовая": ["Почём?", "Стоп"]})
        engine = await ride(ports)
        return engine, ports

    engine, ports = asyncio.run(main())
    assert ports.went() == ["столовая"] and not engine.chains
    assert ports.noted() == [note("столовая", "Почём?")]


# --- память подвела или её нет ----------------------------------------------------------------------------------------


def test_the_route_goes_on_when_the_memory_refuses(monkeypatch):
    ports = Refusing(monkeypatch, [route("столовая", "деканат"), words(PITCH), words(BYE), words(PITCH), words(BYE)],
                     {"столовая": ["Нет."], "деканат": ["Некогда."]})
    drive(ports)
    assert ports.went() == ["столовая", "деканат", "холл"]
    assert ports.noted() == [note("столовая", "Нет."), note("деканат", "Некогда.")], "отказ в столовой - не повтор"


def test_the_route_does_not_wait_for_a_memory_that_hangs(monkeypatch):
    """Память не отвечает: у записи свой короткий срок, остаток маршрута она не съедает."""
    class Hanging(Floor):
        async def execute(self, actions, snapshot, turn_id):
            if actions[0].tool == SAVE:
                self.memory.append((SAVE, dict(actions[0].args), memory.memory_owner(snapshot)))
                await asyncio.Event().wait()
            return await super().execute(actions, snapshot, turn_id)

    monkeypatch.setattr(turn_module, "action_term", lambda actions: 0.05)
    ports = Hanging(monkeypatch, [route("столовая"), words(PITCH), words(BYE)], {"столовая": ["Нет."]})
    engine = drive(ports)
    assert ports.noted() == [note("столовая", "Нет.")] and ports.went() == ["столовая", "холл"] and not engine.chains


def test_a_product_without_the_memory_tool_writes_nothing(neutral_core, monkeypatch):
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH), words(BYE)], {"столовая": ["Нет, спасибо."]})
    drive(ports)
    assert ports.memory == [] and ports.went() == ["столовая", "холл"]


# --- кто запись видит -------------------------------------------------------------------------------------------------


def test_the_record_is_seen_at_the_next_stop_and_not_in_a_usual_turn(monkeypatch):
    async def main():
        ports = Floor(monkeypatch, [route("столовая", "деканат"), words(PITCH), words(BYE), words(PITCH), PASSED,
                                    words("Объехал.")], {"столовая": ["Нет, спасибо."]})
        engine = await ride(ports)
        await engine.run(Addressed("как съездил?", VOICE))
        return [messages[-1]["content"] for messages, _tools in ports.asked]

    asked = asyncio.run(main())
    fact = note("столовая", "Нет, спасибо.")
    assert asked[3].endswith(kn.STOP_NOTE.format(place="деканат", brief=SELL)) and fact in asked[3]
    assert asked[5].endswith("как съездил?") and fact not in asked[5], "книжка - не память о собеседнике"


def test_the_record_is_an_action_of_the_route_without_a_stage_of_its_own(monkeypatch):
    """Лента видит запись действием вереницы; этапа «исполняю» нет: робот в это время уже едет дальше."""
    events = Events()
    ports = Floor(monkeypatch, [route("столовая"), words(PITCH), words(BYE)], {"столовая": ["Нет, спасибо."]})
    drive(ports, events=events)
    actions = [(turn_id, data) for kind, turn_id, data in events.rows if kind == "action" and data["tool"] == SAVE]
    assert [(turn_id, data["status"]) for turn_id, data in actions] == [("t1", "done")]
    chain = [data["phase"] for kind, _turn_id, data in events.rows if kind == "chain"]
    assert chain == ["plan", "step", "step", "end"]
    executing = [turn_id for turn_id, stage, *_rest in ports.stages if stage == "executing"]
    assert executing == ["t1", "t2", "t1"], "дорога, чтение книжки на остановке и дорога обратно - от записи ни одного"


# --- текст записи -----------------------------------------------------------------------------------------------------


def stop(*said, place="столовая", done=0):
    return stop_notes.StopNotes(place=place, words=said, done=done)


@pytest.mark.parametrize("goal, done, tail", [
    (Goal("sell", 3, "газета"), 3, "; продано 2 (газета)"),
    (Goal("give", 3, "приглашение"), 2, "; роздано 1 (приглашение)"),
    (Goal("ask", 5, ""), 4, "; опрошено 3"),
    (Goal("sell", 3, "газета"), 1, ""),
    (None, 0, ""),
])
def test_the_record_tells_what_was_done_at_this_stop_only(goal, done, tail):
    assert stop_notes.record(stop("Да.", done=1), SELL, goal, done) == note("столовая", "Да.", done=tail)


def test_every_goal_has_its_word_for_the_record():
    assert set(kn.ROUTE_NOTE_VERBS) == set(kn.GOAL_KINDS)


@pytest.mark.parametrize("notes, asked", [
    (stop("Да.", place=""), SELL),
    (stop(), SELL),
    (stop(" "), SELL),
    (stop("Да."), ""),
])
def test_no_place_no_words_or_no_business_make_no_record(notes, asked):
    assert stop_notes.record(notes, asked, None, 0) == ""


def test_a_long_talk_keeps_its_end():
    """Разговор длиннее записи: остаётся конец - чем кончилось, без пропусков; длинная фраза - началом и «…»."""
    speech = "слово " * 40
    said = ["Да?", *(f"{n}. {speech}" for n in range(1, 7))]
    fact = stop_notes.record(stop(*said, "Ладно, беру."), SELL, None, 0)
    quotes = fact.split("ответили: ")[1]
    assert len(quotes) <= kn.ROUTE_NOTE_WORDS_MAX_CHARS + len(", ") * 6
    assert quotes.endswith("слово…», «Ладно, беру.»") and "6. " in quotes and "1. " not in quotes
    assert "Да?" not in quotes, "короткое начало через выпавшую середину - уже другой разговор"


@pytest.mark.parametrize("words_of_person, limit, quoted", [
    ("Нет, спасибо.", 100, "«Нет, спасибо.»"),
    ("  Нет,\n спасибо. ", 100, "«Нет, спасибо.»"),
    ("Приходите завтра после обеда", 16, "«Приходите…»"),
    ("Приходите, завтра", 12, "«Приходите…»"),
    ("Приходите", 4, "«Прих…»"),
    ("   ", 100, ""),
])
def test_quote_is_whole_words_within_the_limit(words_of_person, limit, quoted):
    assert ac.quote(words_of_person, limit) == quoted


def test_the_rule_tells_the_model_not_to_write_an_answer_nobody_gave_yet():
    [rule] = [rule for rule in kn.PROMPT_RULES if rule.key == "stop"]
    assert "in the arrival turn nobody has answered you yet" in rule.text and "`memory_save`" in rule.text
