"""Выступление переживает прыжок стенных часов.

Колонка в дороге, 30.12.2026: включилась со вчерашним временем, через 13 минут телефон дал интернет, chrony переставил часы на
83 тыс. секунд, и сторож её хоста выключил сказку («поток TTS дольше 90 с», «микрофон заглушён 83429 с»). У робота сторож
выступления мерил теми же часами: «нет событий 83429 с — снимаю». Батареек часов нет ни там, ни там.
"""

import heapq

import pytest

from perform_sim import Sim

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Performance
from rob_box_dialog.plan.step_clock import StepClock, shift

TALE = (
    "Жил в одном доме старый воробей. Он был очень точным: каждое утро садился на одну и ту же ветку, ровно в семь часов.",
    "Однажды воробей опоздал на минуту, и ветка под ним обледенела. Молчи уж, сказал воробей, сегодня я сам себя поправил.",
    "И они промолчали вместе, очень вежливо и очень точно. А на следующее утро воробей снова чирикнул три раза.",
)
DAY_S = 83429.0
BAR_S = 2.0  # 120 BPM, 4/4


def jump(sim, step_s, told=True):
    """Часы стены прыгнули: всё, что уже звучит и ждёт, случится через столько же секунд, а отметки - в новом времени.
    ``told`` - выступлению о прыжке сказали (:class:`StepClock`)."""
    sim.t += step_s
    sim._q = [(when + step_s, order, fn) for when, order, fn in sim._q]
    heapq.heapify(sim._q)
    sim._ready = {speech_id: ready + step_s for speech_id, ready in sim._ready.items()}
    for heard in {id(one): one for one in (*sim.heard, *([sim._playing] if sim._playing else []))}.values():
        heard.at, heard.start = heard.at and heard.at + step_s, heard.start + step_s
        heard.end = None if heard.end is None else heard.end + step_s
    if sim.track_started_at is not None:
        sim.track_started_at += step_s
    if told:
        shift(sim.block, step_s)


def tale():
    sim = Sim(Performance(kind="tale", segments=TALE, backing="none"))
    sim.start()
    sim.run(5.0)
    assert sim.block.phase == "running" and sim.heard[0].text == TALE[0], "первая реплика звучит"
    return sim


@pytest.mark.parametrize("step_s", [DAY_S, 910.0, 3.0, -600.0], ids=["day", "boards_29_12", "small", "back"])
def test_the_tale_goes_on_after_the_clock_was_set(step_s):
    sim = tale()
    jump(sim, step_s)
    sim.run(300)
    assert (sim.block.ended, sim.block.end_reason) == (True, "done")
    assert [heard.text for heard in sim.segments_heard()] == list(TALE)
    assert all(heard.outcome == "finished" for heard in sim.heard)
    for before, after in zip(sim.heard, sim.heard[1:]):
        assert after.start - before.end < 2.0, "и без паузы на границе"


def test_untold_the_watchdog_takes_the_tale_away():
    """Так было: проверка выше ловит именно этот случай."""
    sim = tale()
    jump(sim, DAY_S, told=False)
    sim.run(5)
    assert (sim.block.ended, sim.block.end_reason) == (True, "lost")


def test_the_rap_keeps_the_beat():
    sim = Sim(Performance(kind="rap", segments=TALE, backing="beat"))
    sim.start()
    sim.run(6.0)
    assert sim.block.backing.state == "playing"
    jump(sim, DAY_S)
    sim.run(300)
    assert sim.block.end_reason == "done"
    for heard in sim.heard:
        bars = (heard.start - sim.track_started_at) / BAR_S
        assert bars == pytest.approx(round(bars), abs=1e-4), heard.text


def test_the_wait_for_the_beat_is_not_cut_short():
    sim = Sim(Performance(kind="rap", segments=TALE, backing="beat"), music_delay_s=4.0)
    sim.start()
    sim.run(1.0)
    jump(sim, DAY_S)
    sim.run(300)
    assert len(sim.backings()) == 1, "второй попытки не понадобилось"
    assert sim.block.end_reason == "done" and sim.block.summary()["synced"]


# --- часы, что замечают прыжок ----------------------------------------------------------------------------------------


class Time:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def test_the_step_is_told_before_the_new_time_is_used():
    wall, steady, told = Time(1000.0), Time(5.0), []
    clock = StepClock(told.append, wall, steady)
    wall.now, steady.now = 1000.1, 5.1
    assert clock() == 1000.1 and told == [], "первый вопрос сверять не с чем"
    wall.now, steady.now = 1000.2 + DAY_S, 5.2
    assert clock() == wall.now and told == [pytest.approx(DAY_S)]
    wall.now, steady.now = wall.now + 0.1, 5.3
    assert clock() == wall.now and len(told) == 1, "о прыжке говорят один раз"
    wall.now, steady.now = 1000.4, 5.4
    clock()
    assert told[1] == pytest.approx(-DAY_S), "и назад тоже"


def test_a_long_silence_and_a_slow_correction_are_not_a_step():
    """Выступлений не было час - часы шли; chrony догоняет малое расхождение плавно."""
    wall, steady, told = Time(1000.0), Time(5.0), []
    clock = StepClock(told.append, wall, steady)
    clock()
    wall.now, steady.now = 4600.0 + kn.CLOCK_STEP_S / 2, 3605.0
    clock()
    assert told == []


def test_a_clock_of_a_test_never_steps():
    """Хост с подставными часами: чужое время стены не сверяют с настоящими монотонными."""
    wall, told = Time(1000.0), []
    clock = StepClock(told.append, wall)
    clock()
    wall.now = 1000.0 + DAY_S
    assert clock() == wall.now and told == []
