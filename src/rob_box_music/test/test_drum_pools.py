"""#6884 (однотипность, ревью аранжировщика): удары электронных стилей — пулы паков Renardo робота, а не по два файла.

Замер ``scripts/music/research/style_variety.py`` (rob_box_project#6885) до правки: у rave, synthwave, chiptune, breaks
и dnb по два звука хэта и клэпа на стиль (эффективно 2.0 варианта). Файлы ``data/sample_renardo_drums.json`` отобраны
по каталогу всех файлов Sound Pi (Штурман, 22.12) и полосам на 44.1 кГц: на 16 кГц робота хэт без энергии в 2–8 кГц
не слышен, клэп/малый без середины — тоже. 24.12 — и акустические стили там, где файлов на роль было один-два.
"""

from __future__ import annotations

import json
import random
from dataclasses import replace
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


#: Насколько удар на потолке ``amp`` может быть тише цели партии: тише — выбор файла менял бы микс стиля. На границе
#: райды джаза и римшот синтвейва (−5.2 дБ): громче их не сделать, а без них пул снова из одного-двух файлов.
QUIET_FILE_DB = 6.0


def _files_of_a_style(style):
    """(окно, роль, файл или бочка, цель роли) всех звуков-файлов стиля: пулы ударов, лупов и бочек по окнам."""
    st = kn.STYLES[style]
    views = [("", st.role_level_db, st.kick_pool)] + [
        (name, window.role_level_db or st.role_level_db, window.kick_pool) for name, window in st.genre_windows.items()]
    for window, levels, kicks in views:
        for role, names in {**st.drum_files, "loop": st.loop_names, "kick": kicks}.items():
            for name in names:
                yield window, role, name, levels[role]


@pytest.mark.parametrize("style", sorted(set(kn.STYLES) - {"club"}))
def test_every_file_of_a_style_is_measured_and_reaches_its_level(style):
    """rob_box_project#3550: уровень файла — замер, а не допущение; на потолке ``amp`` удар не проваливается под цель."""
    for window, role, name, target in _files_of_a_style(style):
        assert name in kn.FILE_LOUDNESS_DB[role], (window, role, name, "нет в data/file_loudness.json")
        unit = kn.FILE_LOUDNESS_DB[role][name] + kn.FILE_SCALE_DB.get(role, 0.0)
        loudest = mix.layer_db(unit, 1.0, kn.MAX_LAYER_AMP)
        assert loudest >= target - QUIET_FILE_DB, (window, role, name, round(loudest, 1), target)


def test_an_unmeasured_file_does_not_get_a_guessed_level():
    """Файл без замера — отказ, а не тихая партия: до #3550 хэты и клэпы играли на 7–26 дБ тише своей цели."""
    track = compose(seeded_plan(ThemeProfile("", "rave", 145, 9, "minor", (), None), 1, 1, set_id="m1"), 1, deck="A")
    stranger = replace(track.parts["hats"], synth_or_sample="sonicpi_bass_hit_c")
    assert "sonicpi_bass_hit_c" not in kn.FILE_LOUDNESS_DB["hats"]
    with pytest.raises(ValueError, match="не замерена"):
        mix.level_amp("hats", stranger)


def test_club_keeps_the_scale_it_was_accepted_by_ear_in():
    """Клуб принят на слух при прежней модели: его бочек и слоёв DJ_Dave в таблице замера нет — уровни не сдвинулись."""
    club = kn.STYLES["club"]
    kicks = set(club.kick_pool) | {kick for window in club.genre_windows.values() for kick in window.kick_pool}
    assert not kicks & set(kn.FILE_LOUDNESS_DB["kick"]), kicks
    assert all(kn.KICK_SOUNDS[kick].loudness_offset_db == 0.0 for kick in kn.FILE_LOUDNESS_DB["kick"])
