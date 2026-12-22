"""Живая форма одной темы (rob_box_project#6949 Ж2): середина формы повторена проходами, тема живёт ~5 минут.

Первый проход — та же форма, что у трека без ``live_s``; повторные проходы — те же секции с меткой
``knowledge.PASS_MARK``: вид секции, роли, слои и LPF стиля — как у секции без метки. Длина — шагами ударных и не
длиннее ``knowledge.LIVE_MAX_BARS``.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from melodies import MELODIES, profile
from rob_box_music import knowledge as kn
from rob_box_music.arrange import compose as cp
from rob_box_music.arrange.live import LIVE_EDGE_BARS, live_form, live_passes, live_transition
from rob_box_music.model import Form, Section, TrackError, live_form as is_live, pulse_faults, validate
from rob_box_music.render.renardo import render
from rob_box_music.set_plan import seeded_plan

STYLES = ("club", "synthwave", "dnb", "lofi", "rock", "jazz")
LIVE_S = 300.0


def _plan(style: str, seed: int):
    return seeded_plan(replace(profile(hooks=tuple(MELODIES)), style=style), seed)


def _seconds(track) -> float:
    return track.form.bars_total * 240.0 / track.bpm


@pytest.mark.parametrize("style", STYLES)
def test_no_live_s_is_the_track_itself(style):
    plan = _plan(style, 3)
    assert cp.compose(plan, 2, melodies=MELODIES, live_s=0) == cp.compose(plan, 2, melodies=MELODIES)


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("track_no", (1, 2, 3))
def test_live_form_repeats_the_middle_for_about_five_minutes(style, track_no):
    plan = _plan(style, 5)
    base = cp.compose(plan, track_no, melodies=MELODIES)
    live = cp.compose(plan, track_no, melodies=MELODIES, live_s=LIVE_S)
    validate(live)
    assert not pulse_faults(live)
    assert is_live(live.form) and not is_live(base.form)
    assert live.form.bars_total % kn.FORM_BARS_STEP == 0 and live.form.bars_total <= kn.LIVE_MAX_BARS
    unit = live.form.bars_total - base.form.bars_total
    two_passes = not any(s.name.endswith(f"{kn.PASS_MARK}3") for s in live.form.sections)
    # ближе к заказу, чем ещё один проход (≤ 32 такта); минимум — два прохода (медленная длинная форма — длиннее)
    assert abs(_seconds(live) - LIVE_S) <= 240.0 * 32 / live.bpm or (two_passes and _seconds(live) > LIVE_S)
    assert unit > 0
    # первый проход и края — секции трека без live_s (fill на стыке проходов — свой: за ним снова дроп или подъём;
    # такты: края — по 16, последняя секция прохода дотянута до шага ударных)
    def plain(sections):
        return [(s.name, s.energy, s.roles) for s in sections if kn.PASS_MARK not in s.name]

    assert plain(live.form.sections) == plain(base.form.sections)
    for edge in ("intro", "outro"):
        assert sum(s.bars for s in live.form.sections if s.name.startswith(edge)) == LIVE_EDGE_BARS
    assert live.transition_out == live_transition(base.transition_out) == live.transition_in
    assert (live.bpm, live.key, live.hook) == (base.bpm, base.key, base.hook)
    by_name = {s.name: s for s in base.form.sections}
    for sec in live.form.sections:
        if kn.PASS_MARK in sec.name:  # проход середины — секция своего вида, роли те же
            twin = by_name[kn.section_base(sec.name)]
            assert kn.section_kind(sec.name) == kn.section_kind(twin.name)
            assert (sec.roles, sec.energy) == (twin.roles, twin.energy)
            assert sec.name in live.harmony.progression


def test_long64_pass_is_padded_to_the_drum_step():
    spec = kn.STYLES["club"].forms["long64"]
    form = live_form(spec, 132, LIVE_S)
    assert sum(b for _n, b, _e, _r in form) % kn.FORM_BARS_STEP == 0
    tails = [(n, b) for n, b, _e, _r in form if kn.section_base(n) == "break2"]
    assert len(tails) >= 2 and all(b == 8 for _n, b in tails)  # 44 такта середины → проход 48: break2 4 → 8


def test_passes_follow_the_tempo_and_the_cap():
    spec = kn.STYLES["club"].forms["club48"]
    assert live_passes(spec, 132, 0) == 1
    assert live_passes(spec, 132, 60) == 2  # живой сет — всегда живая форма: иначе соседние темы не сведутся
    assert live_passes(spec, 132, 300) == 4  # края 2·16 + 4·32 = 160 тактов ≈ 291 с
    assert live_passes(spec, 66, 300) == 2  # вдвое медленнее — вдвое меньше тактов
    capped = live_form(spec, 180, 3600)
    assert sum(b for _n, b, _e, _r in capped) <= kn.LIVE_MAX_BARS


def test_variations_of_a_live_track_keep_its_form():
    plan = _plan("club", 7)
    base = cp.compose(plan, 2, melodies=MELODIES, live_s=LIVE_S)
    for variation in (1, 2):
        track = cp.compose(plan, 2, melodies=MELODIES, live_s=LIVE_S, variation=variation)
        assert (track.form, track.harmony, track.parts["lead"]) == (base.form, base.harmony, base.parts["lead"])
    program = render(base, "A")
    assert program.form_beats == base.form.bars_total * 4


def test_layers_and_lpf_of_a_pass_follow_the_section_without_mark():
    plan = _plan("club", 11)
    live = cp.compose(plan, 2, melodies=MELODIES, live_s=LIVE_S)
    sweeps = live.mix.lpf
    names = [s.name for s in live.form.sections]
    for role, per_section in sweeps.items():
        by_base = {}
        for name, sweep in zip(names, per_section):
            by_base.setdefault(kn.section_base(name), set()).add(sweep)
        assert all(len(v) == 1 for v in by_base.values()), (role, by_base)


def _form(*middle):
    roles = frozenset({"kick", "hats", "bass", "pad"})
    return Form((Section("intro", 4, 2, roles), Section("intro_low", 4, 2, roles), *middle,
                 Section("outro", 4, 2, roles), Section("outro_tail", 4, 1, frozenset({"hats", "pad"}))))


@pytest.mark.parametrize("middle, ok", [
    ((Section("drop", 8, 8, frozenset({"kick"})), Section("drop~2", 12, 8, frozenset({"kick"}))), False),  # 36 тактов
    ((Section("drop", 16, 8, frozenset({"kick"})), Section("drop~2", 16, 8, frozenset({"kick"}))), True),  # 48
    ((Section("drop", 128, 8, frozenset({"kick"})), Section("drop~2", 128, 8, frozenset({"kick"}))), False),  # 272
])
def test_validator_bounds_the_live_form(middle, ok):
    """Длина живой формы — шагами ударных и не длиннее ``LIVE_MAX_BARS``; прошла длина — дальше падают уже партии
    (сетки трека под другую форму), но не ``form.bars_total``."""
    track = cp.compose(_plan("club", 1), 1, melodies=MELODIES)
    with pytest.raises(TrackError) as caught:
        validate(replace(track, form=_form(*middle)))
    assert (caught.value.path == "form.bars_total") is (not ok), caught.value


@pytest.mark.parametrize("style", STYLES)
def test_live_themes_blend_for_sixteen_bars_and_club_tracks_still_for_eight(style):
    """Сведение двух тем живого сета — 16 тактов (своп баса и бочки на 8-м), клубная форма — по-прежнему 8."""
    from rob_box_music.diversity import track_history
    from rob_box_music.model import blend_bars

    plan = _plan(style, 9)
    for live_s, bars in ((LIVE_S, 16), (0.0, 8)):
        first = cp.compose(plan, 1, melodies=MELODIES, deck="A", live_s=live_s)
        second = cp.compose(plan, 2, melodies=MELODIES, deck="B", live_s=live_s,
                            history=(track_history(first, plan.set_id),))
        assert blend_bars(first, second) == bars, (style, live_s)
