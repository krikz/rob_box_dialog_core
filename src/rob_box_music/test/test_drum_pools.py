"""#6884 (однотипность, ревью аранжировщика): удары электронных стилей — пулы паков Renardo робота, а не по два файла.

Замер ``scripts/music/research/style_variety.py`` (rob_box_project#6885) до правки: у rave, synthwave, chiptune, breaks
и dnb по два звука хэта и клэпа на стиль (эффективно 2.0 варианта). Файлы ``data/sample_renardo_drums.json`` отобраны
по каталогу всех файлов Sound Pi (Штурман, 22.12) и полосам на 44.1 кГц: на 16 кГц робота хэт без энергии в 2–8 кГц
не слышен, клэп/малый без середины — тоже. 24.12 — и акустические стили там, где файлов на роль было один-два.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from rob_box_music import knowledge as kn
from rob_box_music.arrange import mix
from rob_box_music.arrange.compose import compose
from rob_box_music.set_plan import seeded_plan
from rob_box_music.theme import ThemeProfile

POOLED = ("rave", "synthwave", "chiptune", "breaks", "dnb")
#: (стиль, партия, файлов не меньше): было 2 хэта у lo-fi, 2 райда и 1 педаль у джаза, 2 малых у рока.
WAS_NARROW = (("lofi", "hats", 5), ("jazz", "hats", 5), ("jazz", "clap", 3), ("rock", "clap", 5))
DATA = json.loads((Path(kn.__file__).resolve().parent / "data" / "sample_renardo_drums.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("style", POOLED)
def test_pooled_styles_have_five_or_more_hats_and_claps(style):
    files = kn.STYLES[style].drum_files
    assert len(files["hats"]) >= 5 and len(files["clap"]) >= 5, {r: len(v) for r, v in files.items()}
    assert len(set(files["hats"])) == len(files["hats"]) and len(set(files["clap"])) == len(files["clap"])


def test_every_renardo_drum_is_in_one_pool_of_its_style_and_role():
    owners = {}
    for style, st in kn.STYLES.items():
        for role, names in st.drum_files.items():
            for name in names:
                owners.setdefault(name, []).append((style, role))
    for name in kn.RENARDO_DRUMS:
        meta = DATA["samples"][name]
        assert owners.get(name) == [(meta["style"], kn.DRUM_PART_ROLE[meta["role"]])], (name, owners.get(name))


@pytest.mark.parametrize("name", kn.RENARDO_DRUMS)
def test_renardo_drum_is_audible_on_the_robot_and_lives_in_a_renardo_pack(name):
    meta = DATA["samples"][name]
    info = kn.SAMPLE_CATALOG[name]
    assert info.path.startswith(("0_foxdot_default/", "1_pitchglitch_samples/")), info.path
    assert info.loop_arg == f"../../{info.path}"
    assert 0.03 <= info.seconds <= meta["file_seconds"] <= 1.0, (info.seconds, meta["file_seconds"])
    assert -40.0 <= info.mean_db <= 0.0 and info.peak_db <= 0.0
    if meta["role"] == "pedal":
        assert meta["band_500_2k"] + meta["band_2_8k"] >= 0.4, "глухая педаль хэта на 16 кГц робота не слышна"
    elif kn.DRUM_PART_ROLE[meta["role"]] == "hats":
        assert meta["band_2_8k"] >= 0.4, "хэт, райд или шейкер без 2–8 кГц на 16 кГц робота не слышен"
    else:
        assert meta["band_500_2k"] + meta["band_2_8k"] >= 0.3, "клэп/малый без середины"


def _used_drums(style):
    """Файлы партий хэтов и клэпа в двенадцати сетах стиля по треку."""
    used = {"hats": set(), "clap": set()}
    lo, hi = kn.STYLES[style].bpm
    for seed in range(12):
        rng = random.Random(seed)
        profile = ThemeProfile("", style, rng.randint(lo, hi), rng.randrange(12), "minor", (), None)
        track = compose(seeded_plan(profile, seed, 1, set_id=f"p{seed}"), 1, deck="A")
        for role in used:
            if role in track.parts:
                used[role].add(track.parts[role].synth_or_sample)
    return used


@pytest.mark.parametrize("style", POOLED)
def test_tracks_of_a_style_use_more_than_two_hats_and_claps(style):
    """Двенадцать сетов по треку: звуки хэта и клэпа — не два на весь стиль (было ровно 2)."""
    used = _used_drums(style)
    assert len(used["hats"]) >= 3 and len(used["clap"]) >= 3, used


@pytest.mark.parametrize("style", sorted({style for style, _role, _least in WAS_NARROW}))
def test_acoustic_styles_are_not_stuck_on_one_or_two_drum_files(style):
    used = _used_drums(style)
    for role, least in ((r, n) for s, r, n in WAS_NARROW if s == style):
        files = kn.STYLES[style].drum_files[role]
        assert len(files) == len(set(files)) >= least, files
        assert len(used[role]) >= 3, used


def test_every_drum_of_a_style_reaches_its_level():
    """Удар на потолке ``amp`` не тише цели партии стиля: иначе выбор файла делал бы партию тише."""
    for style, st in kn.STYLES.items():
        for role, names in st.drum_files.items():
            if role not in kn.PACK_DRUM_FRAME:
                continue
            for name in names:
                loudest = mix.layer_db(mix.pack_drum_db(role, name), 1.0, kn.MAX_LAYER_AMP)
                assert loudest >= st.role_level_db[role], (style, role, name, round(loudest, 1))
