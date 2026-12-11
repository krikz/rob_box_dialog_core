"""#4342: правка счёта, который звучит выступлением, продолжает его в новой форме, а не говорит правку поверх.

Марафон 25.11, акт 8, шаг n807 (132/133, единственный красный): «посчитай вслух от одного до сорока» - счёт до сорока в
речь не влезает, и код отдаёт его выступлением из четырёх сегментов (``counting.full_count``). На «и после каждого числа
добавляй слово шаг» модель ответила речью «Один шаг, два шага, три шага, четыре шага, пять шагов.». Правило правки
счёта (``turn.count_edit``, #4207) звучащего счёта не нашло: сегменты отдаёт владелец выступления, в
``TurnLog.sounding`` их нет. Правка прозвучала поверх счёта: числа 1-5 дважды, счёт не продолжен.

Нужно то же, что у счёта речью: звучащее число договаривается, выступление встаёт, дальше - числа, которых человек не
слышал, в форме правки. Сколько он слышал, знает журнал хода: хост пишет туда каждый отзвучавший сегмент
(``turn_log.note_heard``) до ``TurnEngine.speech_ended``. Здесь - ход целиком на двойнике портов; события владельца
выступления тест присылает в том порядке, в каком их шлёт хост (``rob_box_voice.core.plan_host.on_speech``). В конце -
тот же ход с настоящим автоматом выступления (``PerformBlock``) и фейковым владельцем речи (``perform_sim``).
"""

import asyncio
from dataclasses import dataclass
from typing import Any

from perform_sim import Sim

from rob_box_dialog import counting
from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, Performance
from rob_box_dialog.plan.plan_events import PlanEvent
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine, heard_chars
from rob_box_dialog.turn_log import note_heard

N802 = "посчитай вслух от одного до сорока спокойно"
N807 = "и после каждого числа добавляй слово шаг"
#: Счёт до сорока, как его строит код: четыре сегмента по десять чисел, предложение на число.
SEGMENTS = tuple(counting.count_text(range(first, first + 10)) for first in (1, 11, 21, 31))
COUNT = Command(perform=Performance("poem", SEGMENTS, backing="none"))
#: Ответ модели на правку из живого лога 24.11: речь, счёт с единицы до пяти.
EDIT = "Один шаг, два шага, три шага, четыре шага, пять шагов."
CUT = "Одиннадцать. Двенадцать. Тринадцать. Четырнадцать."


def _steps(number):
    form = {1: "шаг", 2: "шага", 3: "шага", 4: "шага"}.get(number % 10, "шагов") if not 11 <= number <= 14 else "шагов"
    return f"{counting.say(number).capitalize()} {form}."


class Ports:
    """Двойник транспорта с владельцем выступлений: старт взят, стоп записан; события сегментов тест шлёт сам."""

    def __init__(self, answers, on_stop=lambda: None):
        self.answers, self.said, self.cancels, self.stops, self.performs = list(answers), [], [], [], []
        self._on_stop = on_stop

    async def ask(self, messages, tools, timeout_s):
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, a.tool, kn.TOOL_CLASSES[a.tool],
                             "done", None, dict(a.args)) for n, a in enumerate(actions)]

    def say(self, turn_id, epoch, text, voice=None, emotion=None, boundary="none"):
        self.said.append((text, boundary))
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested", speech_id=""):
        self.cancels.append((speech_id, boundary))

    def stop_perform(self, how, keep_backing=False):
        self.stops.append(how)
        self._on_stop()
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        self.performs.append((turn_id, perf.kind, len(perf.segments), edit))
        return {"status": "pending", "block_id": f"perform-{turn_id}"}


def _engine(*answers, on_stop=lambda: None):
    ports = Ports([Answer(cmd, "deepseek") for cmd in answers], on_stop)
    ids = iter(f"t{n}" for n in range(1, 100))
    return TurnEngine(Session("personality"), ports, system_prompt="Ты робот.", new_id=lambda: next(ids)), ports


def _segment_ended(engine, number, spoken, block_end=""):
    """Конец сегмента ``number`` (с единицы) выступления хода t1, как его шлёт хост: конец блока (если этот сегмент
    его закрыл), услышанное - в журнал хода, конец реплики - движку."""
    if block_end:
        engine.log.performance_ended("t1", block_end, number)
    note_heard(engine.log, "t1", f"seg{number}", SEGMENTS[number - 1], spoken)
    engine.speech_ended(f"seg{number}", spoken)


def _counting(engine):
    asyncio.run(engine.run(Addressed(N802, VOICE)))
    _segment_ended(engine, 1, len(SEGMENTS[0]))


# -- чистые функции ----------------------------------------------------------------------------------------------------


def test_heard_chars_is_the_end_of_the_last_number_the_person_heard():
    count = " ".join(SEGMENTS)
    assert heard_chars(count, "") == 0
    assert heard_chars(count, SEGMENTS[0]) == len(SEGMENTS[0])
    assert heard_chars(count, f"{SEGMENTS[0]} {CUT}") == len(f"{SEGMENTS[0]} {CUT}")
    assert heard_chars(count, "Считаю до сорока.") == 0  # граница просьбы - не прозвучавшее число


def test_continuation_agrees_the_word_with_numbers_the_edit_did_not_name():
    """Правка до пяти, счёт до сорока: «пятнадцать» берёт форму от «пять», «двадцать один» - от «один»."""
    said = len(f"{SEGMENTS[0]} {CUT}")
    assert counting.continued(" ".join(SEGMENTS), said, EDIT) == " ".join(_steps(n) for n in range(15, 41))
    assert "Двадцать один шаг. Двадцать два шага." in counting.continued(" ".join(SEGMENTS), said, EDIT)


# -- ход целиком -------------------------------------------------------------------------------------------------------


def test_count_to_forty_goes_to_the_performance_owner_not_to_speech():
    engine, ports = _engine(COUNT)
    asyncio.run(engine.run(Addressed(N802, VOICE)))
    assert ports.performs == [("t1", "poem", 4, False)] and ports.said == []
    assert engine.log.performing()


def test_edit_of_a_count_performance_stops_it_and_continues_in_the_new_form():
    """n802 → n807: правка пришла на втором сегменте. Счёт с единицы не звучит; выступление встаёт на границе числа,
    продолжение - с первого числа, которого человек не слышал, в форме правки."""
    engine, ports = _engine(COUNT, Command(speech=EDIT))
    _counting(engine)
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    assert ports.stops == ["stop"] and ports.cancels == []
    assert ports.said == []  # правка с единицы не ушла, продолжения ещё нет: звучит «Четырнадцать»
    _segment_ended(engine, 2, len(CUT), block_end="stopped")
    assert ports.said == [(" ".join(_steps(n) for n in range(15, 41)), "sentence")]
    heard = list(counting.said_numbers(f"{SEGMENTS[0]} {CUT}")) + list(counting.said_numbers(ports.said[0][0]))
    assert heard == list(range(1, 41))  # каждое число один раз, подряд


def test_edit_between_segments_continues_at_once():
    """Сегмент отзвучал, следующий ещё не начат: выступление кончается самим стопом, события речи не будет."""
    engine, ports = _engine(COUNT, Command(speech=EDIT))
    ports._on_stop = lambda: engine.log.performance_ended("t1", "stopped", 1)
    _counting(engine)
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    assert ports.said == [(" ".join(_steps(n) for n in range(11, 41)), "sentence")]


def test_count_performance_that_ended_before_the_stop_is_not_repeated():
    """Гонка: счёт досчитал до сорока раньше правки - продолжать нечего, с единицы не начинаем."""
    engine, ports = _engine(COUNT, Command(speech=EDIT))
    _counting(engine)
    for number in (2, 3):
        _segment_ended(engine, number, len(SEGMENTS[number - 1]))
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    _segment_ended(engine, 4, len(SEGMENTS[3]), block_end="done")
    assert ports.stops == ["stop"] and ports.said == []


def test_speech_that_ends_while_the_count_still_sounds_does_not_continue_it():
    """Чужая реплика отзвучала, выступление ещё идёт: продолжение ждёт его конца."""
    engine, ports = _engine(COUNT, Command(speech=EDIT))
    _counting(engine)
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    engine.speech_ended("чужая", 10)
    assert ports.said == []


def test_story_performance_is_not_a_count_and_is_not_stopped():
    story = Command(perform=Performance("story", ("Жил-был ёж.", "Он считал звёзды: одну, две, три."), backing="none"))
    engine, ports = _engine(story, Command(speech=EDIT))
    asyncio.run(engine.run(Addressed("расскажи сказку про ежа", VOICE)))
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    assert ports.stops == [] and ports.said == [(EDIT, "sentence")]


def test_new_count_request_over_a_count_performance_is_not_an_edit():
    engine, ports = _engine(COUNT, Command(speech="Один. Два. Три."))
    _counting(engine)
    asyncio.run(engine.run(Addressed("посчитай до трёх", VOICE)))
    assert ports.stops == []


def test_new_performance_forgets_the_count_of_the_previous_one():
    """Счёт кончился, за ним сказка: правка счёта к сказке не относится."""
    story = Command(perform=Performance("story", ("Жил-был ёж.", "И всё."), backing="none"))
    engine, ports = _engine(COUNT, story, Command(speech=EDIT))
    _counting(engine)
    for number in (2, 3):
        _segment_ended(engine, number, len(SEGMENTS[number - 1]))
    _segment_ended(engine, 4, len(SEGMENTS[3]), block_end="done")
    asyncio.run(engine.run(Addressed("расскажи сказку про ежа", VOICE)))
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    assert ports.stops == [] and ports.said == [(EDIT, "sentence")]


# -- настоящий автомат выступления: стоп на границе числа, хвост не звучит ---------------------------------------------


@dataclass
class HostSim(Sim):
    """``Sim`` и то, что делает хост ноды: события выступления - журналу хода и движку, в порядке
    ``plan_host.on_speech``: автомат (а с ним конец блока), услышанное в журнал, конец реплики движку."""

    engine: Any = None
    turn_id: str = ""

    def apply(self, effects) -> None:
        effects = list(effects)
        super().apply(effects)
        for effect in effects:
            if isinstance(effect, PlanEvent) and effect.kind == "block_end":
                self.engine.log.performance_ended(self.turn_id, effect.reason, effect.segment_no)

    def speech_event(self, kind: str, speech_id: str, **kw) -> None:
        super().speech_event(kind, speech_id, **kw)
        if kind not in ("finished", "cancelled"):
            return
        spoken = int(kw.get("spoken_chars", 0))
        line = self.block.lines.find(speech_id)
        if line is not None and line.speak:  # то же, что ``perform_host.heard``
            chars = len(line.tts_text) if line.state == "done" else min(max(0, spoken), len(line.tts_text))
            if chars > 0:
                note_heard(self.engine.log, self.turn_id, speech_id, line.tts_text, chars)
        self.engine.speech_ended(speech_id, spoken)


class BlockPorts(Ports):
    """Порты с настоящим ``PerformBlock``: старт поднимает автомат, стоп - его «хватит» (дочитать предложение)."""

    engine: Any = None
    sim: Any = None

    def perform(self, turn_id, epoch, perf, edit):
        self.sim = HostSim(perf, synth_s=lambda text: 0.1, engine=self.engine, turn_id=turn_id)
        self.sim.start()
        return {"status": "pending", "block_id": self.sim.block.block_id}

    def stop_perform(self, how, keep_backing=False):
        self.stops.append(how)
        self.sim.apply(self.sim.block.stop(self.sim.t))
        return False


def _block_engine(*answers):
    ports = BlockPorts([Answer(cmd, "deepseek") for cmd in answers])
    ids = iter(f"t{n}" for n in range(1, 100))
    ports.engine = TurnEngine(Session("personality"), ports, system_prompt="Ты робот.", new_id=lambda: next(ids))
    return ports.engine, ports


def _numbers_heard(sim):
    return [n for heard in sim.segments_heard() for n in counting.said_numbers(heard.text[:heard.spoken_chars])]


def test_real_block_finishes_the_sounding_number_stops_and_the_count_goes_on_in_the_new_form():
    """Правка посреди второго сегмента: автомат дочитывает звучащее число, третий и четвёртый сегменты не звучат,
    счёт продолжается речью с первого неуслышанного числа. Каждое число от одного до сорока - один раз."""
    engine, ports = _block_engine(COUNT, Command(speech=EDIT))
    asyncio.run(engine.run(Addressed(N802, VOICE)))
    sim = ports.sim
    sim.run(300, stop=lambda: sim.active_no() == 2)
    sim.run(4.0)  # второй сегмент звучит
    asyncio.run(engine.run(Addressed(N807, VOICE)))
    sim.run(300)
    heard = _numbers_heard(sim)
    assert ports.stops == ["stop"] and sim.block.ended
    assert heard == list(range(1, heard[-1] + 1)) and 10 < heard[-1] < 20  # встал внутри второго сегмента
    assert len(ports.said) == 1 and ports.said[0][1] == "sentence"
    assert ports.said[0][0] == " ".join(_steps(n) for n in range(heard[-1] + 1, 41))
    assert heard + list(counting.said_numbers(ports.said[0][0])) == list(range(1, 41))


def test_real_block_that_counted_to_the_end_leaves_nothing_to_continue():
    engine, ports = _block_engine(COUNT, Command(speech="Готово."))
    asyncio.run(engine.run(Addressed(N802, VOICE)))
    ports.sim.run(300)
    assert _numbers_heard(ports.sim) == list(range(1, 41)) and not engine.log.performing()
    assert engine._perform_counts == {} and ports.said == []
