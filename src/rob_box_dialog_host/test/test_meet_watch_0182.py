"""Кого робот видит и слышит - делам «когда придёт Маша…» (``meet_watch``, ADR-0182)."""

import pytest

from rob_box_dialog_host.meet_watch import BODY_FRAMES, GONE_S, HERE_S, TELL_S, WHO_S, MeetWatch


class Eyes:
    """Наблюдатель и всё, что он сказал: ``(имя, сколько не было, сколько здесь)``."""

    def __init__(self, waiting=True, ready=True, rows=()):
        self.now, self.waiting, self.ready, self.told = 1000.0, waiting, ready, []
        self.watch = MeetWatch(lambda seen: self.told.append(seen), lambda: self.waiting, lambda: self.ready,
                               lambda name: next((row for row in rows if name in row), (name,)), lambda: self.now)

    def see(self, name="", frames=4, step=0.5, **more):
        for _ in range(frames):
            self.watch.face(name, **more)
            self.now += step
        return self

    def names(self):
        return [seen.name for seen in self.told]


def test_the_known_face_is_told_after_two_frames():
    eyes = Eyes()
    eyes.now += 500
    eyes.watch.face("Маша")
    assert eyes.told == [], "один кадр - ещё не Маша"
    eyes.now += 0.5
    eyes.watch.face("Маша")
    [seen] = eyes.told
    assert (seen.name, seen.away, seen.here) == ("Маша", 500.0, 0.5)


def test_a_face_of_one_frame_is_nobody():
    """Чужое лицо в один кадр похоже на Машу: ни встречи, ни «она была здесь»."""
    eyes = Eyes().see("Маша", frames=1)
    eyes.now += 300
    assert eyes.see("Маша").told[0].away == pytest.approx(300.5), "прошлый кадр отсутствия не прервал"


def test_the_marker_and_the_voice_are_believed_at_once():
    eyes = Eyes()
    eyes.watch.face("Маша", sure=True)
    eyes.watch.voice("Денис")
    eyes.watch.voice("")
    eyes.watch.tick()
    assert eyes.names() == ["Маша", "Денис"]


def test_the_one_who_stays_is_told_again_with_the_same_absence():
    """Пока человек здесь, владельцу списка повторяют: он мог перезапускаться."""
    eyes = Eyes()
    eyes.now += 100
    eyes.see("Маша", frames=30)
    assert [round(seen.away) for seen in eyes.told] == [100] * len(eyes.told) and len(eyes.told) == pytest.approx(15 / TELL_S, abs=1)
    assert eyes.told[-1].here > 10


def test_he_left_and_came_back():
    eyes = Eyes().see("Саша")
    eyes.now += GONE_S - 5
    eyes.see("Саша")
    assert eyes.told[-1].here > GONE_S - 10, "отвернулся, но не уходил"
    eyes.now += 600
    eyes.see("Саша", frames=2)
    assert 599 < eyes.told[-1].away < 602 and eyes.told[-1].here < 1


def test_the_busy_robot_keeps_the_deed_for_a_moment():
    eyes = Eyes(ready=False).see("Маша")
    assert eyes.told == []
    eyes.ready, eyes.now = True, eyes.now + 3
    eyes.watch.tick()
    assert eyes.names() == ["Маша"]
    late = Eyes(ready=False).see("Маша")
    late.ready, late.now = True, late.now + HERE_S + 1
    late.watch.tick()
    assert late.told == [], "она уже ушла"


def test_nobody_waits_nobody_is_told():
    eyes = Eyes(waiting=False).see("Маша", frames=20)
    assert eyes.told == []
    eyes.waiting = True
    assert eyes.see("Маша", frames=1).told[0].here > 9, "а давно ли она здесь, робот знает"


def test_somebody_is_told_when_the_face_is_not_known():
    eyes = Eyes()
    eyes.now += 200
    for _ in range(BODY_FRAMES + 6):
        eyes.watch.body(0.8)
        eyes.now += 0.5
    assert [(seen.name, seen.aliases, seen.away) for seen in eyes.told] == [("", (), 200.0)] and eyes.told[0].here >= WHO_S


def test_a_coat_is_not_a_person():
    eyes = Eyes()
    for _ in range(20):
        eyes.watch.body(0.55)
        eyes.now += 0.5
    for _ in range(5):
        eyes.watch.body(0.9)  # мелькнул - и нет
        eyes.now += 10
    assert eyes.told == []


def test_the_known_one_is_not_somebody():
    """«Маша здесь», а не «здесь кто-то есть»: её лицо - тоже человек в кадре."""
    assert set(Eyes().see("Маша", frames=20).names()) == {"Маша"}


def test_the_nickname_comes_with_the_name():
    rows = (("Пётр Сергеевич", "Седой усач"),)
    assert Eyes(rows=rows).see("Пётр Сергеевич").told[0].aliases == ("Седой усач",)
    eyes = Eyes()
    eyes.watch.face("", "Рыжая", sure=True)
    assert (eyes.told[0].name, eyes.told[0].aliases) == ("", ("Рыжая",)), "имени нет - обращаться нечем"


# -- «когда увидишь кошку» --------------------------------------------------------------------------------------------


def test_the_cat_is_told_after_three_frames():
    eyes = Eyes()
    eyes.now += 200
    for frame in range(BODY_FRAMES):
        assert eyes.told == [], f"кадров {frame} - ещё не кошка"
        eyes.watch.thing("cat", 0.8)
        eyes.now += 0.5
    assert [(seen.name, seen.aliases, seen.away) for seen in eyes.told] == [("*cat", (), 200.0)]


@pytest.mark.parametrize("thing, confidence", [("cat", 0.4), ("chair", 0.9), ("", 0.9)])
def test_a_doubtful_cat_and_a_chair_are_not_told(thing, confidence):
    eyes = Eyes()
    for _ in range(20):
        eyes.watch.thing(thing, confidence)
        eyes.now += 0.5
    assert eyes.told == []


def test_the_cat_does_not_hide_the_one_who_came_with_it():
    """Пришёл незнакомый с собакой: «здесь кто-то есть» - и собака."""
    eyes = Eyes()
    eyes.now += 200
    for _ in range(BODY_FRAMES + 6):
        eyes.watch.body(0.8)
        eyes.watch.thing("dog", 0.8)
        eyes.now += 0.5
    assert set(eyes.names()) == {"", "*dog"}
