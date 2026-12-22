"""Вариации трека для живого сета (rob_box_project#6949 Ж1): плеер меняет их на ходу на границе такта.

Вариация меняет только оси аранжировки (рисунки и синты баса и пэда, каркас ударных, слои сэмплов); форма, темп,
тональность, хук, гармония, лид и бочка — те же, иначе правка на ходу сломала бы сетку и тему.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from melodies import MELODIES, profile
from rob_box_music.arrange import compose as cp
from rob_box_music.model import validate
from rob_box_music.set_plan import seeded_plan

STYLES = ("club", "synthwave", "breaks")


def _plan(style: str, seed: int):
    return seeded_plan(replace(profile(hooks=tuple(MELODIES)), style=style), seed)


def _arrangement(track):
    key = track.history_key
    return key.bass_figure, key.pad_figure, key.kit, track.parts["bass"].synth_or_sample, track.parts["pad"].synth_or_sample


@pytest.mark.parametrize("style", STYLES)
def test_variation_zero_is_the_track_itself(style):
    plan = _plan(style, 3)
    assert cp.compose(plan, 1, melodies=MELODIES, variation=0) == cp.compose(plan, 1, melodies=MELODIES)


@pytest.mark.parametrize("style", STYLES)
def test_variations_keep_grid_theme_and_harmony(style):
    plan = _plan(style, 5)
    base = cp.compose(plan, 1, melodies=MELODIES)
    for variation in range(1, 5):
        track = cp.compose(plan, 1, melodies=MELODIES, variation=variation)
        validate(track)
        assert (track.bpm, track.key, track.form, track.harmony) == (base.bpm, base.key, base.form, base.harmony)
        assert track.hook == base.hook
        assert track.parts["lead"] == base.parts["lead"]
        assert track.parts["kick"].synth_or_sample == base.parts["kick"].synth_or_sample
        assert track.history_key.template == base.history_key.template


@pytest.mark.parametrize("style", STYLES)
def test_variations_change_the_arrangement(style):
    """Четыре вариации одного трека дают хотя бы три разных набора (рисунки, кит, синты баса и пэда)."""
    plan = _plan(style, 7)
    looks = {_arrangement(cp.compose(plan, 1, melodies=MELODIES, variation=v)) for v in range(0, 4)}
    assert len(looks) >= 3, looks


def test_negative_variation_is_refused():
    with pytest.raises(ValueError):
        cp.compose(_plan("club", 1), 1, melodies=MELODIES, variation=-1)
