"""Дело на потом - ход диалога (ADR-0182): просьба в срок идёт модели с пометкой, напоминание говорит код; тул виден по словам о
сроке и о событии, а что запланировано, ход знает всегда."""

import asyncio
from datetime import datetime

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later, later_plans, pickup_parties, tools_view
from rob_box_dialog.address import ASK_REPLY, SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.chats import ChatPorts
from rob_box_dialog.command import Command, Form, parse, validate
from rob_box_dialog.later import Due, due_turn
from rob_box_dialog.later_wait import Seen
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import MusicStateRef, Session, SpeakerRef
from rob_box_dialog.turn import Answer, name_answered, settle, tier1_of
from stop_stand import Ports, Road, engine_for, trip, words  # noqa: E402 — стенд рядом

TRIP = Due("act", "поезжай в столовую", asked_at="19:40")
KETTLE = Due("remind", "выключить чайник", "Напоминаю: выключить чайник.")
ROUND = {"do": "act", "when": "каждые 10 минут", "what": "объезжай этаж", "promise": "буду объезжать этаж"}
AGAIN = "Это я делаю каждые десять минут. Больше не надо — скажи «робот, отмени»."


class Planner(Road):
    """Дела на потом держит настоящий список (``later.Later``), поездка идёт, пока её не отпустят."""

    def __init__(self, answers, *plans, **kwargs):
        super().__init__(answers, **kwargs)
        self.now = datetime(2026, 12, 27, 19, 40).timestamp()
        self.book = later.Later("", lambda: self.now, steady=lambda: self.now)
        for plan in plans:
            assert self.book.call(plan).done

    def planned(self):
        return later.planned(self.book.items, self.book._time)

    async def execute(self, actions, snapshot, turn_id):
        if len(actions) > 1:
            return [result for call in actions for result in await self.execute((call,), snapshot, turn_id)]
        [call] = actions
        if call.tool != kn.LATER_TOOL:
            return await super().execute(actions, snapshot, turn_id)
        reply = self.book.call(call.args)
        self.log.append(("later", call.args["do"]))
        return [self.result(call, snapshot, turn_id, "done" if reply.done else "rejected", reply.reason or None, reply.data())]


def put(**args):
    return {"tool": kn.LATER_TOOL, "args": args}


def does(*actions, speech=None):
    return Answer(parse({"speech": speech, "actions": list(actions)}), "stub")


def said(ports):
    return [text for kind, text in ports.log if kind == "say"]


def run(ports, *turns, session=None):
    async def main():
        engine = engine_for(ports, session or Session("personality"))
        for addressed in turns:
            await engine.run(addressed)
            await settle(engine)
        return engine

    return asyncio.run(main())


def test_the_request_goes_to_the_model_with_a_note_of_the_code():
    ports = Ports([Answer(parse({"speech": "Еду.", "actions": [trip("столовая")]}), "stub")])
    run(ports, due_turn(TRIP))
    told = ports.asked[0][0][-1]["content"].splitlines()[-1]
    assert told.startswith("поезжай в столовую") and kn.LATER_NOTE.format(asked="19:40") in told
    assert ("go", "столовая") in ports.log, "ехать велел человек - вопроса «Поехать?» нет"


def test_the_reminder_is_said_by_the_code():
    ports = Ports([])
    engine = run(ports, due_turn(KETTLE))
    assert (ports.log, ports.asked) == ([("say", "Напоминаю: выключить чайник.")], [])
    window = [(entry.role, entry.for_llm()) for entry in engine.log.window()]
    assert not any(role == "user" and "чайник" in text for role, text in window), "человек этого не говорил"


def test_the_reminder_does_not_take_the_answer_to_a_question():
    """«Как зовут начальника?» - напоминание - «Пётр Сергеевич»: ответ человека видит тулы вопроса, как видел бы без него."""
    ports = Ports([words("Хорошо.")])

    async def main():
        engine = engine_for(ports, Session("personality"))
        engine.asked_words = ("доложи начальнику", engine._clock())
        await engine.run(due_turn(KETTLE))
        return engine.asked_words[0]

    assert asyncio.run(main()) == "доложи начальнику"


def test_the_old_request_has_no_person_beside():
    """Просьбу дал один человек, а рядом сейчас другой: его память и имя ходу не нужны."""
    masha = SpeakerRef(person_ref="p1", name="Маша", name_state="confirmed")
    assert pickup_parties.pickup_speaker(due_turn(TRIP), masha) == SpeakerRef()
    assert pickup_parties.pickup_speaker(Addressed("поезжай в холл", VOICE), masha) is None


@pytest.mark.parametrize("text, seen", [
    ("через пять минут поезжай в столовую", True), ("в три часа включи музыку", True), ("каждый час говори время", True),
    ("напомни выключить чайник", True), ("поставь таймер", True), ("сколько ещё осталось?", True), ("постой в холле десять минут", True),
    ("когда придёт Маша, поздоровайся с ней", True), ("скажи, если кто войдёт", True), ("что у тебя запланировано?", True),
    ("завтра съезди на кухню", True), ("вечером включи музыку", True), ("в новый год поздравь всех", True), ("в обед позови всех", True),
    ("расскажи сказку перед сном", False), ("поздравь всех с новым годом", False), ("доброе утро", False),
    ("поезжай в столовую через холл", False), ("расскажи анекдот", False), ("поезжай в аудиторию сто один", False),
])
def test_the_tool_is_seen_by_the_words_about_time(text, seen):
    names = [tool.name for tool in tools_view.available_tools(Session("personality", owners=OWNERS).snapshot, text=text)]
    assert (kn.LATER_TOOL in names) is seen and len(names) <= kn.TOOLS_VISIBLE_MAX


@pytest.mark.parametrize("text, kept", [("на десять", True), ("в пять", True), ("напомни про врача", False), ("поезжай через пять минут", False)])
def test_a_number_alone_answers_the_last_turn(text, kept):
    """«На сколько сделать громкость?» - «На десять»: музыка прошлого хода остаётся в срезе, хотя «на десять» - и время."""
    groups = tools_view.groups_for(Session("personality", owners=OWNERS).snapshot, text, carry=("music",))
    assert ("music" in groups) is kept and kn.LATER_GROUP in groups


def test_music_does_not_push_the_tool_out():
    """«Через полчаса включи музыку» под играющий сет: шесть тулов музыки, а дело на потом всё равно видно."""
    names = [tool.name for tool in tools_view.available_tools(Session("personality", owners=OWNERS).snapshot, text="через полчаса поезжай в холл и включи музыку")]
    assert {kn.LATER_TOOL, kn.TRIP_OFFER_TOOL} <= set(names)


def test_a_product_without_the_owner_does_not_see_it():
    owners = [owner for owner in OWNERS if owner != "later"]
    names = [tool.name for tool in tools_view.available_tools(Session("personality", owners=owners).snapshot, text="поставь таймер на пять минут")]
    assert kn.LATER_TOOL not in names


# -- что запланировано, ход знает всегда ------------------------------------------------------------------------------


def robot():
    """Сессия робота: владельцы тулов - все."""
    return Session("personality", owners=OWNERS)


def seen_by(ports, text):
    """Снимок хода и тулы, что увидела модель на реплику."""
    run(ports, Addressed(text, VOICE), session=robot())
    messages, tools = ports.asked[-1]
    return messages[-1]["content"], tools


def test_the_plan_is_in_the_picture_and_the_tool_is_there_for_any_words():
    """«Я передумал» - слов о сроке нет, а дело есть."""
    told, tools = seen_by(Planner([words("Хорошо.")], ROUND), "Робот, я передумал")
    assert "каждые десять минут буду объезжать этаж" in told and kn.LATER_TOOL in tools
    told, tools = seen_by(Planner([words("Хорошо.")]), "Робот, я передумал")
    assert later_plans.SECTION not in told and kn.LATER_TOOL not in tools


@pytest.mark.parametrize("text, seen", [("Робот, перестань объезжать и выключи музыку", True), ("Робот, сделай музыку громче", False)])
def test_a_full_slice_gives_the_place_only_to_a_cancel(text, seen):
    session = robot()
    offered = [tools_view.get_tool(name) for name in list(kn.TOOL_CLASSES)[:kn.TOOLS_VISIBLE_MAX] if name != kn.LATER_TOOL]
    offered += [tools_view.get_tool(kn.EDIT_TOOL)] * (kn.TOOLS_VISIBLE_MAX - len(offered))
    names = [tool.name for tool in later_plans.with_tool(Planner([], ROUND), offered, session.snapshot, text)]
    assert (kn.LATER_TOOL in names, len(names)) == (seen, kn.TOOLS_VISIBLE_MAX)


def test_a_chat_sees_its_own_reminders():
    base = Planner([])
    base.planned = lambda: later.planned(base.book.items, base.book._time, "telegram:7")
    base.book.call({"do": "remind", "when": "через час", "what": "про врача"}, chat="telegram:7")
    assert later_plans.titles(ChatPorts(base, 7, lambda *a, **k: None)) == ["через час напомнить про врача"]
    assert later_plans.titles(ChatPorts(Ports([]), 7, lambda *a, **k: None)) == []


# -- рядом с поездкой -------------------------------------------------------------------------------------------------


async def rides(ports, *lines):
    """Реплики по порядку; каждая поездка доезжает сразу."""
    engine = engine_for(ports, Session("personality"))
    for line in lines:
        await engine.run(line if isinstance(line, Addressed) else Addressed(line, VOICE))
        while engine.chains:
            await asyncio.sleep(0)
            if ports.going is not None and not ports.going.done():
                ports.arrive()
    return ports


def test_the_timer_starts_before_the_trip():
    """«Поставь таймер на пять минут и поезжай в столовую»: таймер идёт сейчас, а не с приезда."""
    ports = Planner([does(trip("столовая"), put(do="timer", when="5 минут"), speech="Еду в столовую.")])
    asyncio.run(rides(ports, "Робот, поезжай в столовую и поставь таймер на пять минут"))
    assert [row for row in ports.log if row[0] != "ask"][:3] == [
        ("later", "timer"), ("say", "Таймер на пять минут поставил."), ("say", "Еду в столовую.")]
    assert said(ports)[-1].startswith("Приехал")


def test_the_model_does_not_repeat_what_the_tool_said():
    ports = Planner([does(trip("столовая"), put(do="timer", when="5 минут"), speech="Ставлю таймер на пять минут и еду в столовую.")])
    asyncio.run(rides(ports, "Робот, поезжай в столовую и поставь таймер на пять минут"))
    assert [text for text in said(ports) if "аймер" in text] == ["Таймер на пять минут поставил."]


def test_the_way_back_is_put_off_after_the_arrival():
    """«Постой в холле десять минут и вернись»: срок - с приезда, и о нём говорит тул, а не «Сделал: через 10 минут»."""
    back = put(do="act", when="через 10 минут", what="вернись на точку старта", promise="вернусь на точку старта")
    ports = asyncio.run(rides(Planner([does(trip("холл"), back)]), "Робот, постой в холле десять минут и вернись"))
    assert [row for row in ports.log if row[0] != "ask"] == [
        ("say", "Еду: холл. Потом — вернусь на точку старта."), ("go", "холл"), ("later", "act"),
        ("say", "Готово. Доехал: холл. Через десять минут вернусь на точку старта.")]


def test_nothing_is_put_off_when_the_robot_did_not_arrive():
    back = put(do="act", when="через 10 минут", what="вернись на точку старта", promise="вернусь на точку старта")

    async def main():
        ports = Planner([does(trip("холл"), back)])
        engine = engine_for(ports, Session("personality"))
        await engine.run(Addressed("Робот, постой в холле десять минут и вернись", VOICE))
        await asyncio.sleep(0.01)
        ports.going.set_result(("rejected", kn.NAV_GOAL_STALLED))
        await settle(engine)
        return ports

    ports = asyncio.run(main())
    assert ports.book.items == [] and said(ports)[-1].endswith("На потом не поставил: вернусь на точку старта.")


# -- стоп посреди повторяющейся просьбы -------------------------------------------------------------------------------


async def stopped(ports, *lines):
    """Подошёл срок «объезжай этаж», робот поехал, а человек говорит ``lines``."""
    engine = engine_for(ports, robot())
    await engine.run(due_turn(Due("act", "объезжай этаж", asked_at="19:40")))
    await asyncio.sleep(0.01)
    for line in lines:
        turn = asyncio.ensure_future(engine.run(Addressed(line, VOICE)))
        await asyncio.sleep(0.01)
        if ports.going is not None and not ports.going.done():
            ports.going.set_result(("rejected", kn.NAV_CANCELED))
        await turn
        await settle(engine)
    return ports


def test_the_stop_does_not_cancel_the_plan_and_the_robot_says_so():
    ports = asyncio.run(stopped(Planner([does(trip("холл"), speech="Объезжаю.")], ROUND), "Робот, стой"))
    assert said(ports)[-1] == f"Остановился. {AGAIN}" and len(ports.book.items) == 1


def test_the_cancel_in_the_same_phrase_is_done_by_the_tool():
    """Сухой стенд 27.12.2026: на «хватит, больше не объезжай, отмени» робот остановился, ответил «Я и так стою», а через десять
    минут поехал снова."""
    halt = {"tool": kn.STOP_TOOL, "args": {}}
    ports = Planner([does(trip("холл"), speech="Объезжаю."), does(put(do="cancel", what="объезд этажа"), halt)], ROUND)
    asyncio.run(stopped(ports, "Робот, хватит, больше не объезжай, отмени"))
    assert said(ports)[-2:] == ["Остановился.", "Отменил обещание: каждые десять минут буду объезжать этаж."] and ports.book.items == []
    assert kn.LATER_TOOL in ports.asked[-1][1]


@pytest.mark.parametrize("text", ["стоп таймер", "хватит напоминать", "хватит меня будить"])
def test_the_stop_word_before_a_deed_is_not_a_stop(text):
    """Живая модель 28.12.2026: код отрезал «стоп», модель видела «таймер» и отвечала, сколько осталось, - 5 из 5."""
    ports = Planner([does(put(do="cancel", what="таймер"))], {"do": "timer", "when": "20 минут"})
    run(ports, Addressed(text, VOICE), session=robot())
    assert text in ports.asked[0][0][-1]["content"] and said(ports) == ["Отменил: таймер на двадцать минут."]


@pytest.mark.parametrize("text, plan, whole", [
    ("хватит объезжать этаж", ROUND, True), ("хватит ездить туда-сюда", ROUND, True), ("хватит, расскажи анекдот", ROUND, False),
    ("хватит объезжать этаж", None, False),
])
def test_enough_of_the_plan_is_told_to_the_model_as_a_whole(text, plan, whole):
    """Стоп делает код, а «объезжать этаж» без «хватит» звало бы объезжать."""
    ports = Planner([words("Хорошо.")], *([plan] if plan else []))
    run(ports, Addressed(text, VOICE), session=robot())
    assert ("хватит" in ports.asked[0][0][-1]["content"].splitlines()[-1]) is whole


def test_a_trip_that_was_asked_once_has_no_again():
    ports = Planner([does(trip("холл"), speech="Еду.")], {**ROUND, "when": "через час"})
    assert said(asyncio.run(stopped(ports, "Робот, стой")))[-1] == "Остановился."


# -- что заказывает код, без модели -----------------------------------------------------------------------------------


BARK = put(do="act", when="когда увидишь собаку", what="полай", promise="полаю")
CHOIR = put(do="act", when="в полночь", what="спой хором катюшу", promise="спою хором катюшу")
SIREN = put(do="act", when="через минуту", what="включи сирену и мигалку", promise="включу сирену и мигалку")


@pytest.mark.parametrize("text, deed", [
    ("Робот, когда увидишь собаку, полай", BARK), ("Робот, в полночь спой хором катюшу", CHOIR),
    ("Робот, в полночь спой хором катюшу и поздравь всех", CHOIR), ("Робот, через минуту включи сирену и мигалку", SIREN),
])
def test_what_the_code_orders_by_itself_is_put_off_too(text, deed):
    """Крик зверя, песню хора и сирену заказывает код: робот лаял, пока его просили ждать собаку (4 из 4, сухой стенд 28.12.2026)."""
    ports = Planner([does(deed)])
    run(ports, Addressed(text, VOICE), session=robot())
    assert [row for row in ports.log if row[0] not in ("ask", "say")] == [("later", "act")] and len(ports.asked) == 1


def test_now_the_code_still_orders_it():
    ports = Planner([])
    run(ports, Addressed("Робот, полай", VOICE), session=robot())
    assert ports.asked == [] and any(kn.CHIMERA_TOOL in str(row) for row in ports.log)


# -- модель забыла о просьбе в срок -----------------------------------------------------------------------------------


def test_the_model_that_forgot_the_reminder_is_asked_again():
    """«Съезди в холл, а через час напомни мне про врача» - «Еду в холл.», и напоминания не было (2 ответа из 12)."""
    ports = Planner([does(trip("холл")), does(trip("холл"), put(do="remind", when="через час", what="про врача"))])

    async def main():
        engine = engine_for(ports, robot())
        await engine.run(Addressed("Робот, съезди в холл, а через час напомни мне про врача", VOICE))
        while engine.chains:
            await asyncio.sleep(0)
            if ports.going is not None and not ports.going.done():
                ports.arrive()

    asyncio.run(main())
    assert kn.LATER_FORGOTTEN_HINT in ports.asked[1][0][-1]["content"]
    assert [row for row in ports.log if row[0] in ("go", "later")] == [("later", "remind"), ("go", "холл")]


def test_the_hour_is_asked_and_answered_without_the_name():
    """«Завтра съезди в столовую» - «Во сколько?» - «в десять»: ответ без «робот», и тул в срезе по словам просьбы."""
    ports = Planner([does(put(do="act", when="завтра", what="съезди в столовую")),
                     does(put(do="act", when="завтра в десять", what="съезди в столовую", promise="съезжу в столовую"))])

    async def main():
        engine = engine_for(ports, robot())
        await engine.run(Addressed("Робот, завтра съезди в столовую", VOICE))
        assert said(ports) == ["Во сколько? Скажи час — запомню."]
        frame = engine.session.snapshot.top(kn.ASK_REPLY_SCENE)
        await engine.run(Addressed("в десять", ASK_REPLY))
        return frame

    assert asyncio.run(main()) is not None, "окно ответа без имени"
    assert said(ports)[-1] == "Завтра в десять утра съезжу в столовую." and kn.LATER_TOOL in ports.asked[-1][1]


DINNER = {"do": "remind", "when": "когда придёт Маша", "what": "ужин в холодильнике"}


def test_a_promise_to_wait_for_a_person_needs_the_tool():
    """«Расскажи Маше анекдот, когда она придёт» - «Договорились, как только увижу Машу, расскажу», и ничего (12 из 12)."""
    ports = Planner([words("Хорошо, передам."), does(put(**DINNER))])
    run(ports, Addressed("Робот, когда придёт Маша, передай ей, что ужин в холодильнике", VOICE), session=robot())
    assert kn.LATER_FORGOTTEN_HINT in ports.asked[1][0][-1]["content"]
    assert said(ports) == ["Когда придёт Маша, передам: ужин в холодильнике."]


@pytest.mark.parametrize("text", ["Робот, когда придёт Маша?", "Робот, ты не знаешь, когда придёт Маша?", "Робот, когда Маша уйдёт?"])
def test_when_she_comes_is_a_question(text):
    ports = Planner([words("Не знаю.")])
    run(ports, Addressed(text, VOICE), session=robot())
    assert len(ports.asked) == 1


def test_the_request_survives_the_question_about_the_name():
    """«Когда я вернусь, напомни про цветы» - «Как тебя зовут?» - «меня зовут Саша»: модель знакомилась, а о цветах забывала
    (15 из 24). Теперь ход знает просьбу, а команду без неё модели возвращают."""
    flowers = put(do="remind", when="когда я вернусь", what="про цветы")
    ports = Planner([does(flowers), words("Приятно познакомиться, Саша!"), does(flowers)])
    heard = iter(["когда я вернусь, напомни про цветы", "меня зовут Саша"])
    usual = ports.book.call
    ports.book.call = lambda args: usual(args, heard=next(heard))
    run(ports, Addressed("Робот, когда я вернусь, напомни про цветы", VOICE), Addressed("меня зовут Саша", ASK_REPLY), session=robot())
    assert "просьба «Робот, когда я вернусь, напомни про цветы» ещё не записана" in ports.asked[1][0][-1]["content"]
    assert kn.LATER_FORGOTTEN_HINT in ports.asked[2][0][-1]["content"]
    assert said(ports) == ["А как тебя зовут? Без имени я тебя потом не узнаю.", "Когда вернёшься, напомню про цветы."]


@pytest.mark.parametrize("answer, meets", [("Саша", True), ("меня зовут Саша", True), ("не скажу", False)])
def test_a_bare_name_is_an_introduction(answer, meets):
    """«Как тебя зовут?» - «Саша»: робот знакомится, иначе ждать Сашу ему нечем - ни лица, ни голоса под этим именем."""
    ports = Planner([does(put(do="remind", when="когда я вернусь", what="про цветы")), words("Хорошо."), words("Хорошо.")])

    async def main():
        engine = engine_for(ports, robot())
        await engine.run(Addressed("Робот, когда я вернусь, напомни про цветы", VOICE))
        named = name_answered(engine, ASK_REPLY, answer)
        await engine.run(Addressed(answer, ASK_REPLY))
        return named, name_answered(engine, ASK_REPLY, answer)

    named, later_on = asyncio.run(main())
    assert (named, later_on) == ("Саша" if meets else "", ""), "вопрос - одному ходу"
    assert (kn.NAME_OWNER_TOOL in ports.asked[1][1]) is meets


def test_from_whom_is_answered_by_his_own_name():
    """«Передай ей, что я задержусь» - «От кого?» - «Саша»: это он сам, с ним и знакомимся."""
    late = put(do="remind", when="когда придёт Маша", what="я задержусь")
    ports = Planner([does(late), words("Хорошо."), words("Хорошо.")])
    run(ports, Addressed("когда придёт Маша, передай ей, что я задержусь", VOICE), Addressed("Саша", ASK_REPLY), session=robot())
    assert said(ports)[0] == "От кого передать? Назови имя." and kn.NAME_OWNER_TOOL in ports.asked[1][1]


def test_another_request_after_the_question_is_not_the_answer():
    """«Как тебя зовут?» - «Робот, расскажи анекдот»: с именем робота просят и о другом - модель решает сама."""
    ports = Planner([does(put(do="remind", when="когда я вернусь", what="про цветы")), words("Приходит муж домой с цветами…")])
    run(ports, Addressed("Робот, когда я вернусь, напомни про цветы", VOICE), Addressed("Робот, расскажи анекдот", VOICE), session=robot())
    assert "если это ответ на твой вопрос" in ports.asked[1][0][-1]["content"] and len(ports.asked) == 2


PARTY = {"do": "act", "when": "когда я скажу «вечеринка»", "what": "включи музыку", "promise": "включу музыку"}


def test_the_word_is_written_down_by_the_code_when_the_model_only_promises():
    """«Хорошо, буду лаять, когда скажете „фас“» - и со второго раза одними словами (2 ответа из 4, сухой стенд 28.12.2026)."""
    asks = Answer(parse({"speech": "Договорились!", "ask": {"text": "Говорите «фас»?", "expects": "free"}}), "stub")
    ports = Planner([asks, words("Хорошо, буду лаять, когда скажете «фас».")])
    run(ports, Addressed("если я скажу фас полай", VOICE), session=robot())
    assert kn.LATER_FORGOTTEN_HINT in ports.asked[1][0][-1]["content"]
    assert said(ports) == ["Запомнил: когда скажешь «фас» — полай. Помню, пока не отменишь."] and ports.book.items[0].text == "полай"


def test_the_word_is_forgotten_by_the_code_when_the_model_only_says_so():
    ports = Planner([words("Хорошо, забыл."), words("Забыл, честно.")], PARTY)
    run(ports, Addressed("забудь слово вечеринка", VOICE), session=robot())
    assert said(ports) == ["Отменил обещание: когда скажешь «вечеринка», включу музыку."] and ports.book.items == []


def test_a_word_that_was_said_is_a_request_for_now():
    """Ход по условному слову: просьба - сейчас, и «откладывать» её снова модель не просят."""
    ports = Planner([words("Лови анекдот.")], {**PARTY, "what": "расскажи анекдот, когда закончится песня"})
    run(ports, later.word_turn(ports.book.items[0], Addressed("вечеринка", VOICE), ports.book._time), session=robot())
    assert said(ports) == ["Лови анекдот."] and "[сказали условное слово «вечеринка»" in str(ports.asked[0][0][-1])


def test_never_mind_is_not_a_request():
    ports = Planner([does(put(do="act", when="завтра", what="съезди в столовую")), words("Хорошо.")])
    run(ports, Addressed("Робот, завтра съезди в столовую", VOICE), Addressed("не надо, забудь", ASK_REPLY), session=robot())
    assert len(ports.asked) == 2 and said(ports)[-1] == "Хорошо."


def test_the_model_talks_to_the_one_who_came():
    """Просил Саша, а перед роботом Степаныч: говорить - с ним; памяти и имени Саши ходу не нужно."""
    due = Due("act", "спроси, где ключи", asked_at="в 15:20", met="Степаныч", by="Саша")
    ports = Ports([words("Степаныч, а где ключи?")])
    run(ports, due_turn(due))
    told = ports.asked[0][0][-1]["content"].splitlines()[-1]
    assert told == "спроси, где ключи" + kn.LATER_MET_NOTE.format(asked="в 15:20", by=" (просит Саша)", who="Степаныч")
    assert said(ports) == ["Степаныч, а где ключи?"]
    assert kn.LATER_MET_STRANGER in due_turn(due._replace(met="*")).later


def test_the_one_who_came_answers_without_the_name_of_the_robot():
    """Просил Саша, а отвечает Степаныч - другим голосом и с другой стороны: ответ всё равно его, а не мимо."""
    session = robot()
    session.set_speaker(SpeakerRef(person_ref="p1", name="Саша", name_state="confirmed", azimuth_deg=-60.0))
    ports = Ports([words("Степаныч, а где ключи?")])
    run(ports, due_turn(Due("act", "спроси, где ключи", asked_at="в 15:20", met="Степаныч", by="Саша")), session=session)
    frame = session.snapshot.top(kn.ASK_REPLY_SCENE)
    assert frame is not None and (frame.payload["person_ref"], frame.payload["azimuth_deg"]) == (None, None)


def test_the_model_knows_who_answers():
    """«Ключи у вахтёра» говорит Степаныч, а модель сказала ему же: «Степаныч сказал, что ключи у вахтёра»."""
    due = Due("act", "спроси, где ключи", asked_at="в 15:20", met="Степаныч", by="Саша")
    ports = Ports([words("Степаныч, а где ключи?"), words("От кабинета, не знаете?"), words("Спасибо!"), words("Полдень.")])
    run(ports, due_turn(due), Addressed("какие ключи", ASK_REPLY), Addressed("у вахтёра", ASK_REPLY), Addressed("Робот, который час?", VOICE),
        session=robot())
    note = kn.LATER_ANSWER_NOTE.format(who="Степаныч")
    assert [note in messages[-1]["content"] for messages, _ in ports.asked[1:3]] == [True, True], "и после встречного вопроса"
    assert all(note not in messages[-1]["content"] for messages, _ in (ports.asked[0], *ports.asked[3:]))


@pytest.mark.parametrize("speech, heard", [(None, "Спасибо, передам."), ("Спасибо, Степаныч! Передам.", "Спасибо, Степаныч! Передам.")])
def test_the_answer_goes_to_the_one_who_asked_and_not_to_the_memory(speech, heard):
    """«Ключи у вахтёра» модель клала в память, незнакомому голосу та отказывала: «Не узнаю твой голос, поэтому не запомню»."""
    due = Due("act", "спроси, где ключи", asked_at="в 15:20", met="Степаныч", by="Саша")
    note = {"tool": kn.MEMORY_SAVE_TOOL, "args": {"text": "ключи у вахтёра"}}
    ports = Ports([words("Степаныч, а где ключи?"), does(note, speech=speech)])
    run(ports, due_turn(due), Addressed("ключи у вахтёра", ASK_REPLY), session=robot())
    assert said(ports)[-1] == heard and not any(kn.MEMORY_SAVE_TOOL in map(str, row) for row in ports.log)


def test_what_was_done_is_in_the_picture():
    """«Ты передал Маше?» - отвечает раздел снимка; отменять уже нечего, и тула дел в срезе нет."""
    ports = Planner([words("Да, передал.")], DINNER)
    ports.now += 600
    ports.book.met(Seen("Маша", (), 1e6, 0.0))
    told, tools = seen_by(ports, "Робот, ты видел Машу?")
    assert "уже сделано в 19:50, встретил: Маша" in told and kn.LATER_TOOL not in tools


def test_words_do_not_cancel_the_deed():
    """«Хорошо, будильник на семь утра отменил. Спи спокойно.» - а тула нет: в семь робот разбудил бы (1 ответ из 5)."""
    alarm = {"do": "remind", "when": "завтра в 7 утра", "what": "пора вставать"}
    ports = Planner([words("Хорошо, будильник отменил. Спи спокойно."), does(put(do="cancel", what="будильник"))], alarm)
    run(ports, Addressed("Робот, не надо меня будить", VOICE), session=robot())
    assert kn.LATER_NOT_CANCELLED_HINT in ports.asked[1][0][-1]["content"]
    assert (said(ports), ports.book.items) == (["Отменил: завтра в семь утра напомнить: пора вставать."], [])


@pytest.mark.parametrize("answer, plans, asks", [
    ("Таймер поставил.", (), 2), ("Таймер поставил, он ещё идёт.", ({"do": "timer", "when": "20 минут"},), 1), ("Таймер отменил.", (), 1),
])
def test_a_claim_is_checked_by_the_plan(answer, plans, asks):
    ports = Planner([words(answer)] * 2, *plans)
    run(ports, Addressed("Робот, что там с таймером?", VOICE), session=robot())
    assert len(ports.asked) == asks


def test_the_new_year_is_not_now():
    """«В новый год поздравь всех с праздником»: модель поздравляла сразу - 12 ответов из 12."""
    later_one = does(put(do="act", when="в новый год", what="поздравь всех с Новым годом", promise="поздравлю всех"))
    ports = Planner([words("С Новым годом, друзья!"), later_one])
    run(ports, Addressed("Робот, в новый год поздравь всех с праздником", VOICE), session=robot())
    assert kn.LATER_NOT_NOW_HINT in ports.asked[1][0][-1]["content"]
    assert said(ports) == ["В новогоднюю полночь поздравлю всех."]


def test_a_question_about_the_new_year_is_answered_at_once():
    ports = Planner([words("Буду катать гостей.")])
    run(ports, Addressed("Робот, а что ты делаешь в новый год?", VOICE), session=robot())
    assert (len(ports.asked), said(ports)) == (1, ["Буду катать гостей."])


def test_the_deed_itself_is_not_put_off_again():
    ports = Planner([words("Народ, обед в час!")])
    run(ports, due_turn(Due("act", "напомни всем про обед в час", asked_at="09:00")), session=robot())
    assert (len(ports.asked), said(ports)) == (1, ["Народ, обед в час!"])


def test_a_question_with_the_same_words_is_answered():
    ports = Planner([words("В семь у нас совещание."), words("В семь у нас совещание.")])
    run(ports, Addressed("Робот, напомни, что у нас завтра в семь", VOICE), session=robot())
    assert said(ports) == ["В семь у нас совещание."]


@pytest.mark.parametrize("text", ["Робот, поставь таймер", "Робот, напомни, как тебя зовут", "Робот, поезжай в холл"])
def test_no_time_in_the_words_no_retry(text):
    ports = Planner([words("Хорошо.")])
    run(ports, Addressed(text, VOICE), session=robot())
    assert len(ports.asked) == 1


# -- музыка уже играет ------------------------------------------------------------------------------------------------


@pytest.fixture
def music_on():
    """Робот, у которого играет музыка."""
    session = robot()
    session.set_music(MusicStateRef(state="playing"))
    return session


OFF_LATER = put(do="act", when="когда все уйдут", what="выключи музыку", promise="выключу музыку")


@pytest.mark.parametrize("text", [
    "Робот, когда все уйдут, выключи музыку", "робот когда все уйдут выключи музыку", "Робот, выключи музыку, когда придёт Маша",
    "Робот, через час выключи музыку", "Робот, выключи музыку, через час", "Робот, через час выключи музыку и включи свет",
])
def test_the_music_is_not_stopped_before_its_time(music_on, text):
    """Код выключал музыку на первых же словах «выключи музыку»: робот замолчал сразу, а ждать стало нечего (№38, 28.12.2026)."""
    ports = Planner([does(OFF_LATER)])
    run(ports, Addressed(text, VOICE), session=music_on)
    assert len(ports.asked) == 1 and [row for row in ports.log if row[0] not in ("ask", "say")] == [("later", "act")]


@pytest.mark.parametrize("text, rest", [
    ("Робот, выключи музыку", ""), ("Робот, выключи музыку, на сегодня хватит", ""), ("робот если не сложно выключи музыку", ""),
    ("Робот, выключи музыку и через час включи снова", "через час включи снова"),
    ("Робот, выключи музыку, а когда придёт Маша, скажи ей привет", "когда придёт Маша, скажи ей привет"),
])
def test_the_music_is_stopped_now(music_on, text, rest):
    command, _used = tier1_of(text, "", music_on.snapshot)
    assert command is not None and command.kind in (kn.MUSIC_OFF_KIND, "stop_all") and command.rest == rest


def test_a_product_without_the_tool_stops_it_at_once():
    """Колонка ждать не умеет - пусть хоть замолчит."""
    session = Session("personality", owners=())
    session.set_music(MusicStateRef(state="playing"))
    assert tier1_of("когда все уйдут выключи музыку", "", session.snapshot)[0].kind == kn.MUSIC_OFF_KIND


# -- что запланировано ------------------------------------------------------------------------------------------------


CAT = {"do": "act", "when": "когда увидишь кошку", "what": "пришли фото", "promise": "пришлю фото"}


@pytest.mark.parametrize("text", ["Робот, что у тебя запланировано?", "робот что он тебя запланировано", "Робот, чего ты ждёшь?", "Робот, какие у тебя планы?"])
def test_the_list_is_told_by_the_code(text):
    """Модель отвечала из разговора и назвала слово, которое уже забыла по просьбе (№38, 28.12.2026)."""
    ports = Planner([], CAT)
    run(ports, Addressed(text, VOICE), session=robot())
    assert ports.asked == [] and said(ports) == ["Когда увижу кошку, пришлю фото."]


def test_nothing_is_planned():
    ports = Planner([words("Захватить мир. Шучу.")])
    run(ports, Addressed("Робот, что у тебя запланировано?", VOICE), Addressed("Робот, какие у тебя планы?", VOICE), session=robot())
    assert said(ports) == ["На потом ничего не запланировано.", "Захватить мир. Шучу."] and len(ports.asked) == 1


@pytest.mark.parametrize("text", [
    "Робот, запланируй поездку на завтра", "Робот, отмени всё, что запланировано", "Робот, что ты делаешь?", "Робот, какой план у этого здания?",
    "Робот, через час скажи, что у нас запланировано",
])
def test_not_a_question_about_plans(text):
    assert not later_plans.asked(text, True)


@pytest.mark.parametrize("speech, planned, valid", [
    ("Помню: когда увижу кошку, пришлю фото.", True, True), ("Жду слова «вечеринка» - когда скажешь, включу весёлую музыку.", True, True),
    ("В семь утра включу музыку.", True, True), ("Когда увижу кошку, пришлю фото.", False, False),
    ("Когда увижу кошку, пришлю фото. А сейчас включу музыку.", True, False), ("Хорошо, пришлю фото.", True, False),
])
def test_words_about_the_plan_are_not_a_promise_for_now(speech, planned, valid):
    """«Когда увижу кошку - пришлю фото» отбили дважды как обещание без тула, и робот сказал «Этого я не сделал» (№38, 28.12.2026)."""
    verdict = validate(parse({"speech": speech}), ["later"], form=Form(planned=planned))
    assert isinstance(verdict, Command) is valid
