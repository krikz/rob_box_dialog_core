"""«Стоп», пока хор готовится, и «хватит петь» под хором (rob_box_project#5542).

Робот обещает: «Раскладываю на голоса — через минуту-другую спою хором» и молчит, пока голоса считаются. «Стоп» в этой
тишине гасить было нечего - через минуту хор всё-таки вступал. А «хватит петь», когда хор уже звучал, гасило только речь:
для диалога поёт сам робот, а не плеер, и хор пел дальше. Снимок плеера теперь говорит о том и о другом.
"""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from robot_wake_fixture import ROBOT_WAKE
from test_turn import Ports, _engine, _run

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.grammar import match
from rob_box_dialog.interrupt import on_interrupt
from rob_box_dialog.music_state import MusicStateMemory, after_stop, music_ref
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import MusicStateRef, Session
from rob_box_dialog.turn import outcome_phrase

QUIET = replace(Session("personality").snapshot, wake_words=ROBOT_WAKE)
PREPARING = replace(QUIET, music=MusicStateRef(preparing="Катюша"))
CHOIR = replace(QUIET, music=MusicStateRef("playing", track_id="choir1", title="Катюша", song=True))
SYNTH = replace(QUIET, music=MusicStateRef("playing", track_id="t1", title="клубный трек"))
CANCELLED = frozenset(phrases.catalog()[kn.ORDER_CANCELLED_SAID])
STOPPED = frozenset(phrases.catalog()[kn.MUSIC_STOP_SAID])


def _tools(text, snap):
    return [call.tool for call in on_interrupt(text, snap).music]


@pytest.mark.parametrize("text", ["Робот, стоп", "Робот, хватит", "Робот, стой", "Робот, хватит петь",
                                  "Робот, останови хор", "Робот, хватит песен", "Робот, помолчи", "Робот, тишина"])
def test_a_stop_in_the_silence_cancels_the_order_that_is_being_prepared(text):
    assert _tools(text, PREPARING) == ["stop_music"]
    assert match(text, PREPARING).rest == "", "«хор» после стопа - не новая просьба"


@pytest.mark.parametrize("text", ["Робот, стоп, а музыку оставь", "Робот, помолчи, а музыку оставь", "Робот, хватит читать",
                                  "Робот, хватит петь, а музыку оставь"])
def test_a_stop_that_leaves_the_music_or_names_the_reading_keeps_the_order(text):
    assert _tools(text, PREPARING) == []


@pytest.mark.parametrize("text", ["Робот, отмени песню", "Робот, отмени хор", "Робот, выключи хор", "Робот, выключи музыку"])
def test_the_order_is_cancelled_by_its_name(text):
    for snap in (PREPARING, CHOIR):
        assert match(text, snap).kind == kn.MUSIC_OFF_KIND
    assert match(text, QUIET) is None, "отменять нечего - решает модель"


@pytest.mark.parametrize("text", ["Робот, не отменяй песню", "Робот, отмени поездку", "Робот, хорошо"])
def test_other_words_are_not_a_stop_of_the_music(text):
    assert match(text, PREPARING) is None


def test_enough_singing_is_about_the_song_that_sounds():
    assert match("Робот, хватит петь", CHOIR).kind == "stop_all" and _tools("Робот, хватит петь", CHOIR) == ["stop_music"]
    for snap in (SYNTH, QUIET):  # поёт сам робот, а дека играет бит: речь гаснет, плеер - нет, как раньше
        assert match("Робот, хватит петь", snap).kind == "stop_speech" and _tools("Робот, хватит петь", snap) == []
    assert match("Робот, хватит петь, а музыку оставь", CHOIR).kind == "stop_speech"
    assert _tools("Робот, хватит читать", CHOIR) == [] and _tools("Робот, помолчи", CHOIR) == []


def _with(engine, music):
    engine.session._snap = replace(engine.session.snapshot, music=music, wake_words=ROBOT_WAKE)


def _said(ports):
    return [text for text, _voice, _emotion in ports.said]


def test_the_robot_says_that_it_cancelled_the_order_and_does_not_ask_the_model():
    ports = Ports(outcomes={"stop_music": ("done", {"was_playing": False, kn.ORDER_CANCELLED_FIELD: True})})
    engine = _engine(ports)
    _with(engine, PREPARING.music)
    _run(engine, "Робот, стоп")
    assert ports.executed == [[("stop_music", {})]] and ports.asked == []
    assert len(ports.said) == 1 and _said(ports)[0] in CANCELLED


def test_hush_cancels_the_order_without_a_word_and_holds_the_silence():
    ports = Ports(outcomes={"stop_music": ("done", {"was_playing": False, kn.ORDER_CANCELLED_FIELD: True})})
    engine = _engine(ports)
    _with(engine, PREPARING.music)
    _run(engine, "Робот, помолчи")
    assert ports.executed == [[("stop_music", {})]] and ports.said == []
    assert engine.session.snapshot.top("Silence") is not None


def test_a_stop_in_the_middle_of_a_reading_cancels_the_choir_ordered_over_it():
    """«Хором спой эту песню» посреди рэпа: чтение снимает свой бит само, но хор после него тоже не нужен."""
    ports = Ports(perform_owns_music=True,
                  outcomes={"stop_music": ("done", {"was_playing": True, kn.ORDER_CANCELLED_FIELD: True})})
    engine = _engine(ports)
    _with(engine, MusicStateRef("playing", title="бит", preparing="прочитанное"))
    _run(engine, "Робот, хватит")
    assert ports.performs == ["stop"] and ports.executed == [[("stop_music", {})]]
    assert _said(ports)[0] in STOPPED


def test_the_reading_alone_still_takes_its_beat_away_itself():
    ports = Ports(perform_owns_music=True)
    engine = _engine(ports)
    _with(engine, MusicStateRef("playing", title="бит"))
    _run(engine, "Робот, хватит")
    assert ports.performs == ["stop"] and ports.executed == []


def test_the_model_that_cancels_the_order_says_so_too():
    result = ActionResult("t1/0", 0, "personality", "stop_music", kn.TOOL_CLASSES["stop_music"], "done", None,
                          {"was_playing": False, kn.ORDER_CANCELLED_FIELD: True})
    assert outcome_phrase([result]) in CANCELLED
    assert outcome_phrase([replace(result, data={"was_playing": False})]) == phrases.text("music.stop_idle")
    assert outcome_phrase([replace(result, data={"was_playing": True})]) == phrases.text("music.stop_ok")


def _snap(playing=False, **info):
    return SimpleNamespace(ts=100.0, track_id="choir1" if playing else None, stops_at=None, finished_track_id=None, dj=False,
                           dj_info={"enabled": False, **info}, is_playing=lambda now=None: playing)


def test_the_snapshot_of_the_player_tells_what_sings_and_what_is_coming():
    assert music_ref(_snap(True, title="Катюша", content=kn.MUSIC_SONG)) == MusicStateRef(
        "playing", track_id="choir1", title="Катюша", song=True)
    assert music_ref(_snap(True, title="Космос")) == MusicStateRef("playing", track_id="choir1", title="Космос")
    assert music_ref(_snap(**{kn.MUSIC_PREPARING: "Катюша"})) == PREPARING.music
    assert music_ref(_snap()) == MusicStateRef()


def test_the_model_reads_that_the_song_is_on_its_way():
    memory = MusicStateMemory()
    assert "preparing" not in memory.section(now=101.0)
    memory.observe_state(_snap(**{kn.MUSIC_PREPARING: "Катюша"}))
    section = memory.section(now=101.0)
    assert section["playing"] == "no" and section["preparing"] == "Катюша"
    assert "preparing" not in after_stop(section), "стоп этого хода её отменил"
    memory.observe_state(_snap())
    assert "preparing" not in memory.section(now=102.0)


def test_an_order_over_the_playing_music_is_seen_as_well():
    engine = _engine(Ports())
    _with(engine, MusicStateRef("playing", title="Космос", preparing="Катюша"))
    snap = engine.session.snapshot
    assert snap.music_playing and snap.music_ahead and not QUIET.music_ahead
    asyncio.run(engine.run(Addressed("Робот, громче", VOICE)))
    assert engine._ports.executed == [[("set_music_volume", {"action": "louder"})]]
