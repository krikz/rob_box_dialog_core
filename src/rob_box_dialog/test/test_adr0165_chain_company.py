"""Пока вереница идёт, робот не молчит: слова по ходу и лица пауз (ADR-0165 §9.5, §12 п. 12).

Слово владельца 05.11.2026 (Telegram, 09:17Z): «пока вереница идёт, робот не молчит — коротко комментирует по ходу и
показывает анимации»; В8 - «прикинуть, чтоб не было неловкой паузы». До этого робот говорил план, молчал всю дорогу -
минуты - и говорил итог.

Часы петли прыгают к ближайшему таймеру: минуты вереницы идут за миллисекунды, и время в тестах точное. Модели нет:
команда - заготовка, владельцы - заглушки со своей длительностью шага, речь звучит по длине текста.
"""

import asyncio
import re

import pytest
from jumping_loop import jumping_run  # noqa: E402 — стенд рядом

from rob_box_dialog import action_chain as ac
from rob_box_dialog import chain_company as cc
from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import ToolCall, parse
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import MusicStateRef, Session
from rob_box_dialog.turn import Answer, TurnEngine, settle
from rob_box_dialog.words import done_claims

TRIP, DELETE = "navigate_to_waypoint", "delete_waypoint"
PLAN = "Сейчас сделаю."


def trip(name, **extra):
    return ToolCall(TRIP, {"waypoint": name}, **extra)


def delete(name):
    return ToolCall(DELETE, {"name": name})


# --- слова: что сделано и какой шаг идёт ---------------------------------------------------------------------------


def outcomes(chain, *statuses, **extra):
    return [ac.StepOutcome(step, status, **extra) for step, status in zip(chain.steps, statuses)]


def test_news_names_what_is_done_and_the_step_that_goes_now():
    chain = ac.chain_of([trip("столовая"), trip("аудитория 101"), trip("холл")])
    said = ac.step_news(chain, outcomes(chain, "done"), 1)
    assert said == f"{phrases.text('chain.did.trip', items='столовая')} {phrases.text('chain.next.trip', items='аудитория 101')}"
    assert said == "Доехал: столовая. Дальше: аудитория 101."


def test_news_folds_quick_steps_into_one_phrase():
    chain = ac.chain_of([delete(name) for name in ("кухня", "диван", "окно", "стол")])
    assert ac.step_news(chain, outcomes(chain, "done", "done"), 2) == "Удалил: кухня, диван. Дальше: окно."


def test_failed_step_that_does_not_stop_the_chain_is_named_with_its_reason():
    chain = ac.chain_of([delete("кухня"), delete("диван")])
    fresh = outcomes(chain, "rejected", note="Такой точки нет.")
    assert ac.step_news(chain, fresh, 1) == "Не удалил: кухня. Такой точки нет. Дальше: диван."


def test_first_step_is_named_by_the_plan():
    chain = ac.chain_of([trip("столовая"), trip("холл")])
    assert ac.step_news(chain, (), 0) == ""


def test_stop_where_the_robot_spoke_is_not_named_again():
    chain = ac.chain_of([trip("столовая", say="Приятного аппетита!"), trip("холл")])
    assert ac.step_news(chain, outcomes(chain, "done", said=True), 1) == "Дальше: холл."


def test_turn_in_place_on_a_route_waits_for_the_next_trip():
    """Разворот к гостям - часть приезда: пока робот поворачивается, говорить нечего; о приезде скажет дорога дальше."""
    turn = ToolCall(kn.MOVE_DIRECTION_TOOL, {"direction": kn.TURN_DIRECTIONS[0], "distance": 90})
    chain = ac.chain_of([trip("столовая"), turn, trip("холл")])
    assert ac.step_news(chain, outcomes(chain, "done"), 1) == ""
    assert ac.step_news(chain, outcomes(chain, "done", "done"), 2) == "Доехал: столовая. Дальше: холл."


def test_still_is_only_about_a_long_step():
    assert ac.step_still(ac.chain_of([trip("столовая")]), 0) == phrases.text("chain.still.trip", items="столовая")
    assert ac.step_still(ac.chain_of([delete("кухня")]), 0) == ""


@pytest.mark.parametrize("left, said", [
    (0.4, "Почти на месте: столовая."),
    (1.5, "Почти на месте: столовая."),
    (1.6, "Ещё метра 2 — и столовая."),
    (4.4, "Ещё метра 4 — и столовая."),
    (7.3, "Ещё метров 7 — и столовая."),
    (9.7, "Ещё метров 10 — и столовая."),
    (12.6, "Ещё метров 15 — и столовая."),
    (31.0, "Ещё метров 30 — и столовая."),
    (87.0, "Ещё метров 90 — и столовая."),
])
def test_way_left_is_told_as_a_person_would_say_it(left, said):
    assert ac.step_still(ac.chain_of([trip("столовая")]), 0, left=left) == said


def test_step_without_one_way_to_its_place_is_told_without_meters():
    """Поиск человека объезжает карту, подъезд ведёт свой код: остаток пути навигации - не про них."""
    for tool, args, key in ((kn.FIND_TOOL, {"name": "Максим"}, "chain.still.find"),
                            (kn.APPROACH_TOOL, {"name": "Маша"}, "chain.still.approach")):
        chain = ac.chain_of([ToolCall(tool, args)])
        assert ac.step_still(chain, 0, left=7.0) == phrases.text(key, items=args["name"])


def test_way_left_is_news_when_it_changed_enough():
    """«Ещё метров 40» дважды подряд - будто робот стоит; на треть меньше или в полтора раза больше - новое."""
    assert [now for now in (40, 30, 25, 50, 60) if ac.way_changed(40, now)] == [25, 60]
    assert ac.way_changed(2, 1) and not ac.way_changed(1, 1)
    ride = ac.chain_of([trip("столовая"), delete("кухня")])
    assert ac.step_way(ride, 0, 12.6) == 15 and ac.step_way(ride, 0, None) is None and ac.step_way(ride, 1, 12.6) is None


def test_words_along_the_way_claim_nothing():
    """«Дальше …» и «ещё еду» - не о сделанном (§9.5): сделанное называет ``did`` и только после события владельца."""
    verbs = (kn.CHAIN_VERB_DEFAULT, *kn.CHAIN_VERBS.values())
    for key in {key for verb in verbs for key in (verb.next, verb.still, verb.left, kn.CHAIN_NEAR_PHRASE) if key}:
        for variant in range(len(phrases.catalog()[key])):
            said = phrases.text(key, variant, items="хил-один", meters="метров 15")
            assert done_claims(said) == (), said


def test_every_trip_that_can_last_has_words_for_the_way():
    """Кроме обхода: о нём просят и на ночь - по комнатам робот ездит молча. И кроме поездки за рукой: куда едет, знает только тул."""
    long_trips = [tool for tool in kn.CHAIN_VERBS if tool in kn.LATE_SPOKEN_TOOLS]
    assert long_trips and [tool for tool in long_trips if not kn.CHAIN_VERBS[tool].still] == [
        kn.PATROL_TOOL, kn.FIND_SOUND_TOOL, kn.POINTED_TOOL]


def test_pause_faces_are_scenes_of_the_face():
    known = set(kn.KNOWN_ANIMATIONS) | set(kn.LAB_SCENES)
    assert set(kn.CHAIN_PAUSE_FACES) <= known


# --- счёт тишины ---------------------------------------------------------------------------------------------------


def silent(seconds, k=0, start=None):
    pauses = start or cc.Pauses(k=k)
    for _ in range(int(seconds / 0.5)):
        pauses = pauses.after(0.5, k, False)
    return pauses


def test_nothing_before_the_awkward_pause():
    assert silent(kn.CHAIN_AWKWARD_PAUSE_S - 0.5).fill(news=True, still=True) == ""


def test_news_go_before_a_face_and_a_face_fills_the_rest():
    pause = silent(kn.CHAIN_AWKWARD_PAUSE_S)
    assert pause.fill(news=True, still=False) == cc.NEWS
    assert pause.fill(news=False, still=True) == pause.fill(news=False, still=False) == cc.FACE


def test_still_waits_for_its_own_longer_silence():
    assert silent(kn.CHAIN_COMMENT_EVERY_S).fill(news=False, still=True) == cc.STILL


def test_news_about_a_step_that_could_refuse_at_once_wait_for_its_start():
    parked = silent(30, k=0)
    just_left = parked.after(0.5, 1, False)
    assert just_left.fill(news=True, still=True, start_s=3.0) != cc.NEWS
    assert silent(3, k=1, start=just_left).fill(news=True, still=True, start_s=3.0) == cc.NEWS


def test_sound_and_a_stop_start_the_count_again():
    pause = silent(30)
    assert pause.after(0.5, 0, True).quiet == 0.0 and pause.after(0.5, None, False).quiet == 0.0
    assert pause.spoke().quiet == 0.0


# --- ход: вереница на роботе ---------------------------------------------------------------------------------------


class Ports:
    """Шаг длится ``takes[имя]`` секунд; реплика зазвучит через 0,5 с и звучит секунду на 15 знаков."""

    def __init__(self, answers, takes, outcome=None):
        self.answers, self.takes, self.outcome = list(answers), dict(takes), dict(outcome or {})
        self.engine, self.said, self.faces, self.on_step = None, [], [], None
        self.free_at, self.thinks = 0.0, 0.0

    def now(self):
        return asyncio.get_running_loop().time()

    async def ask(self, messages, tools, timeout_s):
        await asyncio.sleep(self.thinks)
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        [call] = actions
        name = call.args.get("waypoint") or call.args.get("name") or call.tool
        if self.on_step is not None:
            self.on_step(name)
        await asyncio.sleep(self.takes[name])
        status, reason = self.outcome.get(name, ("done", None))
        return [ActionResult(f"{turn_id}/0", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool],
                             status, reason, dict(call.args))]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        speech_id = f"sp{len(self.said) + 1}"
        self.said.append((self.now(), text))
        starts = max(self.now() + 0.5, self.free_at)
        self.free_at = starts + len(text) / 15
        loop = asyncio.get_running_loop()
        loop.call_at(starts, self.engine.speech_started, speech_id)
        loop.call_at(self.free_at, self.engine.speech_ended, speech_id, len(text))
        return speech_id

    def show(self, turn_id, epoch, expression, whose=""):
        self.faces.append((self.now(), expression.emotion))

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


def answer(raw):
    return Answer(parse(raw), lambda data: ())


def drive(actions, takes, outcome=None, source=VOICE, prepare=None, plan=PLAN, meanwhile=None):
    """Команда ``actions`` с фразой плана - до конца вереницы: порт с репликами и лицами по секундам. ``meanwhile`` -
    что происходит рядом, пока робот едет: ``(секунда, слова человека, ответ модели)``."""
    ports = Ports([answer({"speech": plan, "actions": [{"tool": a.tool, "args": dict(a.args)} for a in actions]})],
                  takes, outcome)

    async def person(at, words, reply):
        await asyncio.sleep(at)
        ports.answers += [answer(reply)] if reply else []
        await ports.engine.run(Addressed(words, VOICE))

    async def ride():
        clock = asyncio.get_running_loop().time
        ports.engine = TurnEngine(Session("personality", clock=clock, owners=OWNERS), ports, clock=clock)
        if prepare is not None:
            prepare(ports.engine, ports)
        await ports.engine.run(Addressed("поезжай по точкам и удали лишние", source))
        nearby = asyncio.ensure_future(person(*meanwhile)) if meanwhile else None
        await settle(ports.engine)
        if nearby is not None:
            await nearby

    jumping_run(ride())
    return ports


def along(ports):
    """Реплики между планом и итогом."""
    return ports.said[1:-1]


def test_long_ride_is_not_silent():
    """Поездка 60 с: робот говорит не чаще раза в 20 с, а паузы между словами занимает лицо."""
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 60, "холл": 2})
    on_the_way = [(at, text) for at, text in along(ports) if at < 60]
    still = [phrases.text("chain.still.trip", n, items="столовая") for n in range(4)]
    assert len(on_the_way) == 2 and all(text in still for _, text in on_the_way)
    assert on_the_way[1][0] - on_the_way[0][0] >= kn.CHAIN_COMMENT_EVERY_S
    assert on_the_way[0][1] != on_the_way[1][1]  # одно и то же два раза подряд не говорит
    quiet = sorted([at for at, _ in ports.said] + [at for at, _ in ports.faces])
    gaps = [b - a for a, b in zip(quiet, quiet[1:])]
    assert max(gaps) <= kn.CHAIN_PAUSE_FACE_S + kn.CHAIN_AWKWARD_PAUSE_S + 1.0


def test_long_ride_tells_how_far_it_is_when_navigation_knows():
    """Та же поездка, а навигация называет остаток пути: 30 м со скоростью полметра в секунду."""
    def by_speed(engine, ports):
        ports.trip_left = lambda: 30.0 - ports.now() / 2

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 58, "холл": 2}, prepare=by_speed)
    told = [text for at, text in along(ports) if at < 58]
    assert [re.search(r"метров \d+", text)[0] for text in told] == ["метров 20", "метров 9"]
    assert all(re.fullmatch(r"Ещё метров \d+ — и столовая\.|Осталось метров \d+: столовая\.", text) for text in told)


def test_slow_ride_names_the_way_left_only_when_it_changed():
    """44 м на двух десятых в секунду - три с половиной минуты. Слов по дороге немного, и число в них всякий раз
    новое; тишину между ними занимает лицо."""
    def by_speed(engine, ports):
        ports.trip_left = lambda: max(44.0 - ports.now() / 5, 0.1)

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 219, "холл": 2}, prepare=by_speed)
    told = [text for at, text in along(ports) if at < 219]
    meters = [int(re.search(r"метр\w* (\d+)", text)[1]) for text in told if not text.startswith("Почти")]
    assert meters == [40, 25, 15, 10, 6, 2] and told[len(meters):] in ([], ["Почти на месте: столовая."])
    shown = sorted([at for at, _ in ports.said] + [at for at, _ in ports.faces])
    gaps = [b - a for a, b in zip(shown, shown[1:]) if b < 219]
    assert max(gaps) <= kn.CHAIN_PAUSE_FACE_S + kn.CHAIN_AWKWARD_PAUSE_S + 1.0


def test_robot_that_waits_on_the_way_does_not_repeat_the_number():
    """Встал перед людьми: остаток пути тот же - сказал один раз, дальше только лица."""
    def stands(engine, ports):
        ports.trip_left = lambda: 12.0

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 120, "холл": 2}, prepare=stands)
    assert len([text for at, text in along(ports) if at < 120]) == 1
    assert len([at for at, _ in ports.faces if at < 120]) >= 8


def test_ride_where_navigation_is_silent_goes_without_meters():
    def silent_navigation(engine, ports):
        ports.trip_left = lambda: None

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 30, "холл": 2}, prepare=silent_navigation)
    [text] = [text for at, text in along(ports) if at < 30]
    assert text in [phrases.text("chain.still.trip", n, items="столовая") for n in range(4)]


def test_arrival_is_told_when_the_next_trip_has_started():
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 12, "холл": 12})
    [(at, text)] = along(ports)
    assert re.fullmatch(r"Доехал: столовая\. (Дальше|Следующая остановка|Теперь): холл\.", text)
    assert at == pytest.approx(12 + kn.TRIP_START_WINDOW_S, abs=1.0)


def test_quick_steps_are_not_told_one_by_one():
    """Четыре удаления за две секунды - ни одного слова по ходу, только итог."""
    names = ["кухня", "диван", "окно", "стол"]
    ports = drive([delete(name) for name in names], dict.fromkeys(names, 0.5))
    assert along(ports) == [] and ports.said[-1][1].startswith("Готово. Удалил: кухня, диван, окно, стол.")


def test_a_pack_of_steps_is_told_with_one_phrase():
    names = [f"точка {n}" for n in range(1, 9)]
    ports = drive([delete(name) for name in names], dict.fromkeys(names, 1))
    [(_, text)] = along(ports)
    assert text.startswith("Удалил: точка 1, точка 2") and text.endswith(".") and "Дальше: точка" in text


def test_step_that_refused_at_once_is_not_promised():
    """Второй точки нет: «Дальше: склад.» прозвучало бы за миг до «Не доехал: склад.»."""
    ports = drive([trip("столовая"), trip("склад")], {"столовая": 12, "склад": 0.2}, {"склад": ("rejected", "not_found")})
    assert along(ports) == [] and "Не доехал: склад" in ports.said[-1][1]


def test_music_leaves_no_pause():
    def play(engine, ports):
        ports.on_step = lambda name: engine.session.set_music(MusicStateRef(state="playing"))

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 60, "холл": 2}, prepare=play)
    assert along(ports) == [] and ports.faces == []


def test_silence_keeps_the_ride_wordless():
    """«Замолчи» посреди объезда (В4): робот едет дальше молча, лицо - с заклеенным ртом, а не подмигивает."""
    def hush(engine, ports):
        ports.on_step = lambda name: engine.session.push_scene("Silence", "user")

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 60, "холл": 2}, prepare=hush)
    assert [text for _, text in ports.said] == [PLAN] and ports.faces == []


def test_words_along_the_way_do_not_get_between_a_question_and_its_answer():
    """«Сколько тебе лет?» по дороге: пока робот думает и отвечает, «ещё еду» не звучит; после ответа тишина -
    заново."""
    def slowly(engine, ports):
        ports.on_step = lambda name: setattr(ports, "thinks", 5.0)

    ports = drive([trip("столовая"), trip("холл")], {"столовая": 60, "холл": 2}, prepare=slowly,
                  meanwhile=(18, "сколько тебе лет?", {"speech": "Полтора года."}))
    asked, answered = 18, next(at for at, text in ports.said if text == "Полтора года.")
    assert answered >= asked + 5
    assert not [text for at, text in ports.said if asked <= at < answered]
    after = [at for at, _ in ports.said if at > answered]
    assert min(after) >= answered + kn.CHAIN_COMMENT_EVERY_S
    assert not [at for at, _ in ports.faces if asked <= at < answered]


def test_nothing_along_the_way_after_a_stop():
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 60, "холл": 2}, meanwhile=(10, "робот, стой", None))
    told = [text for at, text in ports.said if at > 10]
    assert told and told[-1].startswith(phrases.text(kn.CHAIN_STOPPED_PHRASE))
    assert not any(word in text for text in told for word in ("Дальше", "еду", "пути", "Качусь"))
    assert not [at for at, _ in ports.faces if at > 10]


def test_operator_task_only_shows_faces():
    """Задание оператора: итог его вереницы молчит, и служебное «ещё еду» людям рядом ни к чему; лицо живёт."""
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 40, "холл": 2}, source="operator")
    assert not any("еду" in text.lower() or "Дальше" in text for _, text in ports.said) and ports.faces


def test_words_along_the_way_are_not_what_repeat_repeats():
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 30, "холл": 2})
    assert along(ports) and "еду" not in ports.engine.log.last_spoken().lower()


def test_broken_company_does_not_stop_the_ride(monkeypatch, caplog):
    monkeypatch.setattr(kn, "CHAIN_PAUSE_FACES", ())
    ports = drive([trip("столовая"), trip("холл")], {"столовая": 30, "холл": 2})
    assert ports.said[-1][1].startswith("Готово.") and "сопровождение упало" in caplog.text
