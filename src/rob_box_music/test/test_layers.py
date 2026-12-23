"""Слои играющего трека (#6949 Ж5 шаг 3, ``rob_box_music.layers``): что ход делает с планом, формой и звуком трека.

Ход — не пересборка: форма, темп, тональность, хук и партии те же, меняется только, что слышно в каждой секции
(``model.Mix.heard``). «Оставь одни барабаны» звучит и в брейке, где барабанов по форме нет.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from melodies import MELODIES, profile
from rob_box_music import knowledge as kn
from rob_box_music.arrange import compose as cp
from rob_box_music.layers import (
    LayerCut,
    enters_in,
    enters_phrase,
    layer_phrases,
    layer_roles,
    missing_phrase,
    plan_layers,
    with_layers,
)
from rob_box_music.model import TrackError, pulse_faults, sounding, validate
from rob_box_music.render.renardo import render
from rob_box_music.set_plan import seeded_plan

STYLES = tuple(kn.STYLES)
ROLES = ("kick", "hats", "clap", "bass", "pad", "lead", "fx")
DRUMS = frozenset({"kick", "hats", "clap"})
LIVE_S = 300.0


def _track(style: str, seed: int = 5, track_no: int = 2):
    plan = seeded_plan(replace(profile(hooks=tuple(MELODIES)), style=style), seed)
    return cp.compose(plan, track_no, melodies=MELODIES, live_s=LIVE_S)


def _cut(kinds, track) -> LayerCut:
    return plan_layers(kinds, track.parts, LayerCut()).cut


def _heard(track):
    """Роли, что звучат в каждой секции, без подъёмов на стыках."""
    return [sounding(track, i) - {"fx"} for i in range(len(track.form.sections))]


# ── План: что ходы реплики сделают со слоями ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kinds,applied,limited,missing,line", [
    (("no_bass",), ("no_bass",), (), (), "без bass"),
    (("no_bass", "no_drums"), ("no_bass", "no_drums"), (), (), "без bass+clap+hats+kick"),
    (("only_drums",), ("only_drums",), (), (), "только clap+hats+kick"),
    (("only_bass", "only_drums"), ("only_bass", "only_drums"), (), (), "только bass+clap+hats+kick"),
    (("no_drums", "kick_back"), ("no_drums", "kick_back"), (), (), "без clap+hats"),
    (("bass_back",), (), ("bass_back",), (), ""),  # не убирали — звук тот же
    (("all_back",), (), ("all_back",), (), ""),
    (("no_bass", "melody_back"), ("no_bass",), ("melody_back",), (), "без bass"),
])
def test_moves_of_a_whole_track(kinds, applied, limited, missing, line):
    plan = plan_layers(kinds, ROLES, LayerCut())
    assert (plan.applied, plan.limited, plan.missing, plan.cut.describe()) == (applied, limited, missing, line)
    assert not plan.silent


def test_only_leaves_what_was_removed_before_out_of_play():
    """«Убери бас» → «оставь одни барабаны» → «верни всё»: последний ход снимает оба."""
    cut = plan_layers(("no_bass",), ROLES, LayerCut()).cut
    cut = plan_layers(("only_drums",), ROLES, cut).cut
    assert cut.audible(ROLES) == DRUMS
    back = plan_layers(("bass_back",), ROLES, cut)
    assert back.applied == ("bass_back",) and back.cut.audible(ROLES) == DRUMS | {"bass"}
    assert plan_layers(("all_back",), ROLES, back.cut).cut == LayerCut()


def test_all_back_cancels_what_was_said_before_it_and_not_after():
    """«Верни всё, только барабаны убери»."""
    cut = LayerCut(muted=frozenset({"bass"}))
    assert plan_layers(("all_back", "no_drums"), ROLES, cut).cut == LayerCut(muted=DRUMS)
    assert plan_layers(("no_drums", "all_back"), ROLES, cut).cut == LayerCut()


def test_a_cut_that_mutes_nothing_is_no_cut():
    """Вернули последний убранный слой — трек снова как сочинён, вместе с подъёмами на стыках."""
    cut = plan_layers(("only_drums",), ROLES, LayerCut()).cut
    assert not cut.hears("fx")
    back = plan_layers(("bass_back", "melody_back", "chords_back"), ROLES, cut).cut
    assert back == LayerCut() and back.hears("fx")


def test_layers_the_track_does_not_have_are_named():
    plan = plan_layers(("no_bass", "no_drums"), ("kick", "hats", "pad", "fx"), LayerCut())
    assert (plan.applied, plan.missing) == (("no_drums",), ("no_bass",))
    assert missing_phrase(plan.missing) == "баса в этом треке нет"


def test_silence_is_refused_and_the_cut_stays():
    """Остались бы одни подъёмы: ход не сделан, слои прежние."""
    was = LayerCut(muted=frozenset({"bass"}))
    plan = plan_layers(("no_drums", "no_melody", "no_chords"), ROLES, was)
    assert plan.silent and plan.cut == was and not plan.applied


def test_layer_of_a_kind():
    assert layer_roles("no_bass") == {"bass"} and layer_roles("all_back") == frozenset()
    assert layer_roles("only_drums") >= DRUMS


# ── Трек с ходом ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("kinds", [
    ("no_bass",), ("no_drums",), ("no_melody",), ("only_drums",), ("only_bass",), ("only_melody", "only_chords"),
    ("only_bass", "only_drums"),
])
@pytest.mark.parametrize("blends", (False, True))
def test_a_cut_track_is_the_same_track_with_other_layers_heard(style, kinds, blends):
    track = _track(style)
    cut = _cut(kinds, track)
    out = with_layers(track, cut, blends)
    validate(out)
    assert (out.form, out.bpm, out.key, out.hook, out.harmony) == (
        track.form, track.bpm, track.key, track.hook, track.harmony)
    assert not pulse_faults(out)
    assert all(roles <= cut.audible(track.parts) for roles in _heard(out))
    assert render(out, "A").code != render(track, "A").code


@pytest.mark.parametrize("style", STYLES)
def test_only_drums_play_in_every_section(style):
    """И в брейке, где по форме одни аккорды: рисунок ударных продлён, тишины нет."""
    track = _track(style)
    out = with_layers(track, _cut(("only_drums",), track))
    drums = frozenset(kn.LAYERS["drums"].roles)
    assert all(roles and roles <= drums for roles in _heard(out))
    breaks = [i for i, sec in enumerate(track.form.sections) if not set(sec.roles) & {"kick", "clap", "hats"}]
    for i in breaks:
        assert _heard(out)[i] & {"kick", "clap", "hats"}


@pytest.mark.parametrize("style", STYLES)
def test_a_removed_layer_keeps_its_notes(style):
    """Убранный слой молчит, а не стёрт: вернётся на том же месте рисунка."""
    track = _track(style)
    out = with_layers(track, _cut(("no_bass",), track))
    assert out.parts["bass"] == track.parts["bass"]
    assert all("bass" not in roles for roles in _heard(out))


@pytest.mark.parametrize("style", STYLES)
def test_no_cut_is_the_track_itself(style):
    track = _track(style)
    assert with_layers(track, LayerCut()) is track
    assert with_layers(track, LayerCut(muted=frozenset({"нет такой роли"}))) is track


@pytest.mark.parametrize("style", STYLES)
def test_a_set_track_is_not_extended_where_it_is_mixed_with_its_neighbour(style):
    """Вход и хвост трека сета — блэнд: бочка и бас там по одному на две деки, рисунок в них не продлевается."""
    track = _track(style)
    out = with_layers(track, _cut(("only_bass", "only_drums"), track), blends=True)
    for i, sec in enumerate(track.form.sections):
        if i == 0 or sec.name.startswith("outro"):
            assert sounding(out, i) <= frozenset(sec.roles)


def test_a_kept_layer_enters_where_the_form_left_it_out():
    """«Оставь только пэд и мелодию» в клубе: мотив звучит с первого такта, а не с первого дропа."""
    track = _track("club")
    out = with_layers(track, _cut(("only_melody", "only_chords"), track))
    assert "lead" not in track.form.sections[0].roles
    assert all({"lead", "pad"} & roles for roles in _heard(out)) and "lead" in _heard(out)[0]


# ── Когда вернувшийся слой зазвучит ───────────────────────────────────────────────────────────────────────────

def test_enters_in_counts_bars_to_the_next_section_with_the_layer():
    track = _track("club")
    first = next(i for i, sec in enumerate(track.form.sections) if "bass" in sec.roles)
    start = sum(sec.bars for sec in track.form.sections[:first])
    assert first > 0
    assert enters_in(track, frozenset({"bass"}), 0) == start
    assert enters_in(track, frozenset({"bass"}), start) == 0


def test_a_layer_may_not_enter_before_the_end_unless_the_form_loops():
    track = _track("club")
    last = track.form.bars_total - 1
    assert "lead" not in sounding(track, len(track.form.sections) - 1)
    assert enters_in(track, frozenset({"lead"}), last) is None
    assert enters_in(track, frozenset({"lead"}), last, loops=True) > 0


@pytest.mark.parametrize("bars,phrase", [
    (0, ""), (1, "услышишь через 1 такт"), (2, "услышишь через 2 такта"), (8, "услышишь через 8 тактов"),
    (11, "услышишь через 11 тактов"), (12, "услышишь через 12 тактов"), (21, "услышишь через 21 такт"),
    (24, "услышишь через 24 такта"), (None, "до конца этого трека уже не услышишь"),
])
def test_enters_phrase(bars, phrase):
    assert enters_phrase(bars) == phrase


@pytest.mark.parametrize("kinds,template,phrases", [
    (("no_bass",), "done", ["убрал бас"]),
    (("no_bass", "no_drums", "no_melody"), "done", ["убрал бас, барабаны и мелодию"]),
    (("no_bass", "drums_back"), "done", ["убрал бас", "вернул барабаны"]),
    (("only_drums", "only_bass"), "done", ["оставил только барабаны и бас"]),
    (("all_back", "no_hats"), "done", ["вернул всё", "убрал хэты"]),
    (("no_bass", "no_drums"), "limit", ["баса и барабанов и так не слышно"]),
])
def test_moves_of_one_kind_are_one_phrase(kinds, template, phrases):
    assert layer_phrases(kinds, template) == phrases


# ── Проверка модели ───────────────────────────────────────────────────────────────────────────────────────────

def test_heard_roles_are_checked_against_the_form_and_parts():
    track = _track("club")
    sections = len(track.form.sections)
    with pytest.raises(TrackError, match="mix.heard"):
        validate(replace(track, mix=replace(track.mix, heard=(frozenset({"kick"}),))))
    with pytest.raises(TrackError, match="роли без партии"):
        validate(replace(track, mix=replace(track.mix, heard=(frozenset({"toms_нет"}),) * sections)))
