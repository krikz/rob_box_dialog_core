"""Раздел ``music_state``: что играет и что играло недавно — из снимка плеера (rob_box_project#3161).

Живой прогон 28.09 22:32: «Робот, выключи музыку» → «Робот, а какую музыку ты сейчас включал?» → «Сейчас играет
клубный трек»: музыка стояла уже 10 с. Раздел говорит только то, что сообщил плеер: играет ли, какой трек, когда
кончится и что замолчало последним. Имя замолчавшего — из снимка, пока он играл: раньше его ждали из топика
``/voice/music/form``, а с тех пор как топик удалён, робот помнил только «без названия».
"""

from __future__ import annotations

from rob_box_dialog.music_state import (
    ENDED_FINISHED,
    ENDED_REPLACED,
    ENDED_STOPPED,
    RECENT_END_WINDOW_S,
    UNNAMED_TRACK,
    MusicStateMemory,
)
from rob_box_dialog_host.music_player_state import (
    STOPS_AT_GRACE_S,
    MusicPlayerState,
    build_music_state_payload,
    parse_music_state,
)

T0 = 1_790_000_000.0
MARCH = "«Имперский марш», синтвейв"


def _snap(**fields) -> MusicPlayerState:
    return parse_music_state(build_music_state_payload(**fields))


def _playing(memory: MusicStateMemory, track_id="club-1", name=MARCH, at=T0, **fields) -> None:
    """Плеер заиграл трек: имя — в фактах ``dj`` того же снимка."""
    memory.observe_state(_snap(playing=True, track_id=track_id, ts=at, dj={"enabled": False, "brief": name}, **fields))


def _idle(memory: MusicStateMemory, at: float, **fields) -> None:
    memory.observe_state(_snap(playing=False, ts=at, **fields))


def test_unknown_before_the_player_reported():
    assert MusicStateMemory().section(now=T0) == {"playing": "unknown", "dj": "unknown"}


def test_playing_track_has_its_name_and_no_end():
    memory = MusicStateMemory()
    _playing(memory)
    section = memory.section(now=T0 + 5)
    assert (section["playing"], section["track"], section["repeat"]) == ("yes", MARCH, "loop")
    assert "ends_in_s" not in section and "last_track" not in section


def test_finite_track_reports_seconds_left():
    memory = MusicStateMemory()
    _playing(memory, stops_at=T0 + 60)
    section = memory.section(now=T0 + 18)
    assert (section["repeat"], section["ends_in_s"]) == ("once", "42")


def test_dj_flag_comes_from_the_snapshot():
    memory = MusicStateMemory()
    memory.observe_state(_snap(playing=True, track_id="x", ts=T0, dj=True))
    section = memory.section(now=T0 + 1)
    assert (section["dj"], section["track"]) == ("on", UNNAMED_TRACK)


def test_what_did_you_just_play_after_a_stop():
    """Дословный сценарий #3161: стоп, через 13 с вопрос — у модели есть и имя, и «остановлен», и когда."""
    memory = MusicStateMemory()
    _playing(memory)
    _idle(memory, T0 + 100)
    section = memory.section(now=T0 + 113)
    assert section["playing"] == "no" and "track" not in section
    assert (section["last_track"], section["last_ended"], section["last_ended_ago_s"]) == (MARCH, ENDED_STOPPED, "13")


def test_silence_from_the_start_remembers_nothing():
    memory = MusicStateMemory()
    _idle(memory, T0)
    assert memory.section(now=T0 + 1) == {"playing": "no", "dj": "off"}


def test_the_name_can_come_later_than_the_track():
    """Имя мелодии сета владелец публикует после старта: помним последнее, что сказал плеер."""
    memory = MusicStateMemory()
    _playing(memory, name="")
    _playing(memory, at=T0 + 3)
    _idle(memory, T0 + 9)
    assert memory.section(now=T0 + 10)["last_track"] == MARCH


def test_finished_by_itself():
    memory = MusicStateMemory()
    _playing(memory, stops_at=T0 + 30)
    _idle(memory, T0 + 30.3, finished_track_id="club-1")
    section = memory.section(now=T0 + 40)
    assert (section["last_track"], section["last_ended"], section["last_ended_ago_s"]) == (MARCH, ENDED_FINISHED, "10")


def test_finished_id_of_another_track_means_stopped():
    memory = MusicStateMemory()
    _playing(memory, track_id="b-2")
    _idle(memory, T0 + 5, finished_track_id="a-1")
    assert memory.section(now=T0 + 6)["last_ended"] == ENDED_STOPPED


def test_replaced_by_another_track():
    memory = MusicStateMemory()
    _playing(memory, track_id="a-1", name="Марио")
    _playing(memory, track_id="b-2", at=T0 + 20)
    section = memory.section(now=T0 + 21)
    assert section["track"] == MARCH  # старое имя за новое не выдаём
    assert (section["last_track"], section["last_ended"]) == ("Марио", ENDED_REPLACED)


def test_finite_track_past_its_end_when_idle_was_lost():
    memory = MusicStateMemory()
    _playing(memory, stops_at=T0 + 30)
    section = memory.section(now=T0 + 30 + STOPS_AT_GRACE_S + 5)
    assert (section["playing"], section["last_track"], section["last_ended"]) == ("no", MARCH, ENDED_FINISHED)


def test_old_ending_is_forgotten():
    memory = MusicStateMemory()
    _playing(memory)
    _idle(memory, T0 + 1)
    assert "last_track" not in memory.section(now=T0 + 1 + RECENT_END_WINDOW_S + 1)


def test_repeated_idle_does_not_move_the_ending():
    memory = MusicStateMemory()
    _playing(memory)
    for later in (10, 15, 20):
        _idle(memory, T0 + later)
    section = memory.section(now=T0 + 30)
    assert (section["last_track"], section["last_ended_ago_s"]) == (MARCH, "20")
