"""Кого робот видит и слышит - делам «когда придёт Маша…» (``meet_watch``, ADR-0182)."""

import pytest

from rob_box_dialog.later_events import LEFT, LEFT_S
from rob_box_dialog_host.meet_watch import (
    BODY_FRAMES,
    EYES_S,
    GONE_S,
    HEARD_S,
    HERE_S,
    LEFT_TELL_S,
    LOWERED_S,
    TELL_S,
    WHO_S,
    MeetWatch,
)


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


# -- «когда все уйдут» ------------------------------------------------------------------------------------------------


def empty(eyes, seconds):
    """Столько секунд камера видит пустую комнату."""
    for _ in range(round(seconds)):
        eyes.now += 1
        eyes.watch.nobody()
        eyes.watch.tick()
    return [seen for seen in eyes.told if seen.name == LEFT]


def test_nobody_for_ten_minutes_is_told():
    eyes = Eyes().see("Маша")
    assert empty(eyes, LEFT_S - 10) == []
    told = empty(eyes, 10 + 2 * LEFT_TELL_S)
    assert len(told) == 3 and told[0].here == pytest.approx(LEFT_S, abs=2) and told[-1].here > told[0].here


def test_the_one_who_talks_beside_has_not_left():
    """Сел сбоку, и камера его не видит, а он говорит."""
    eyes = Eyes().see("Маша")
    assert empty(eyes, 400) == []
    eyes.watch.heard()
    assert empty(eyes, 400) == []


def test_the_silent_camera_does_not_say_nobody():
    eyes = Eyes().see("Маша")
    eyes.now += LEFT_S + 60
    eyes.watch.tick()
    assert [seen.name for seen in eyes.told if seen.name == LEFT] == []
    eyes.watch.nobody()
    eyes.now += EYES_S - 1
    eyes.watch.tick()
    assert eyes.told[-1].name == LEFT


def test_the_cat_alone_is_nobody():
    eyes = Eyes()
    for _ in range(round(LEFT_S) + 5):
        eyes.now += 1
        eyes.watch.thing("cat", 0.9)
        eyes.watch.nobody()
    assert LEFT in eyes.names()


def test_a_sound_is_believed_at_once_and_waits_for_the_busy_robot():
    """Стук короткий, а робот в эту секунду говорил: скажет, когда договорит, - но не через пять минут."""
    ears = Eyes(ready=False)
    ears.now += 300
    ears.watch.sound("knock")
    assert ears.told == []
    ears.ready, ears.now = True, ears.now + HEARD_S - 1
    ears.watch.tick()
    assert [(seen.name, seen.away, seen.here) for seen in ears.told] == [("*knock", 300.0, HEARD_S - 1)]
    late = Eyes(ready=False)
    late.watch.sound("knock")
    late.ready, late.now = True, late.now + HEARD_S + 1
    late.watch.tick()
    assert late.told == []


def test_a_sound_is_nobody():
    """Собака за дверью - не человек рядом: «когда все уйдут» её лай не сбивает, и «кто-нибудь пришёл» - не о ней."""
    ears = Eyes()
    ears.watch.sound("bark")
    ears.now += LEFT_S
    ears.watch.sound("bark")
    ears.watch.nobody()
    ears.watch.tick()
    assert set(ears.names()) == {"*bark", LEFT}


def test_an_unknown_sound_is_not_told():
    ears = Eyes()
    ears.watch.sound("thunder")
    assert ears.told == []


def test_a_raised_hand_is_told_at_once_with_its_place():
    eyes = Eyes()
    eyes.now += 300
    eyes.watch.sign("hand_up", -0.4)
    assert [(seen.name, seen.away, seen.here, seen.place) for seen in eyes.told] == [("*hand_up", 300.0, 0.0, -0.4)]
    eyes.watch.sign("thumb_up")
    assert len(eyes.told) == 1, "такого знака нет"


def test_the_hand_lowered_and_raised_again_is_a_new_sign():
    eyes = Eyes()
    for _ in range(10):
        eyes.watch.sign("hand_up", 0.1)
        eyes.now += 0.2
    assert {seen.away for seen in eyes.told} == {0.0}, "всё та же рука"
    eyes.now += LOWERED_S + 5
    eyes.watch.sign("hand_up", 0.7)
    assert eyes.told[-1].away == pytest.approx(LOWERED_S + 5.2) and eyes.told[-1].place == 0.7


def test_a_hand_raised_to_the_busy_robot_waits_a_little():
    eyes = Eyes(ready=False)
    eyes.watch.sign("hand_up")
    eyes.ready, eyes.now = True, eyes.now + HERE_S - 1
    eyes.watch.tick()
    assert eyes.names() == ["*hand_up"]


def test_how_long_nobody_is_near():
    """Знает об этом и тот, кто ничего не ждёт: «разбилось стекло, а рядом никого»."""
    eyes = Eyes(waiting=False)
    eyes.now += 100
    assert eyes.watch.alone() == 0.0, "камера ещё не сказала ни слова"
    eyes.watch.nobody()
    assert eyes.watch.alone() == 100.0
    eyes.watch.heard()
    eyes.now += 7
    assert eyes.watch.alone() == 7.0
    eyes.now += EYES_S
    assert eyes.watch.alone() == 0.0, "камера замолчала"
