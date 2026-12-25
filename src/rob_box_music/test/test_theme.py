"""PR-3a ADR-0149 §4.7: тема → профиль без LLM; хуки темы есть в локальной RTTTL-библиотеке и звучат.

Вторая половина теста открывает архив ``rob_box_mcp_tools/data/rtttl_melodies.jsonl.gz`` штатной
``RtttlLibrary`` (во временной SQLite) — как его откроет движок плеера. Пакет ставится отдельно от
монорепо — пропуск (как ``test_knowledge_legacy``).
"""

from __future__ import annotations

import pathlib
import sys

import pytest

from melodies import compose_p
from rob_box_music import knowledge as kn
from rob_box_music.diversity import track_history
from rob_box_music.theme import HOOK_POOL, POOL_HOOKS, WIDE_POOL, WIDE_POOL_HOOKS, match_row, seeded_profile

#: Темы серии приёмки (ADR-0149 §7.1) и ещё одна → строка таблицы.
THEMES = {
    "космос": "space", "космическая дискотека": "space", "киберпанк": "cyber", "роботы будущего": "cyber",
    "детский праздник": "kids", "славянская вечеринка": "slavic", "русская народная": "slavic",
    "новый год": "winter", "зимняя сказка": "winter", "к новому году": "winter",
    "новогодний праздник": "winter", "детский новогодний утренник": "winter",
}


@pytest.mark.parametrize("text,row", THEMES.items())
def test_theme_words_pick_the_row(text, row):
    assert match_row(text) == row
    prof = seeded_profile(text)
    assert prof.row == row and prof.source == "theme" and prof.hook_ids == kn.THEMES[row].hooks
    lo, hi = kn.THEMES[row].bpm
    assert lo <= prof.bpm <= hi and 0 <= prof.root <= 11 and prof.mode == kn.THEMES[row].mode


@pytest.mark.parametrize("text", ["новый сет", "новая программа", "что-нибудь новое", "новый годный трек"])
def test_the_word_new_alone_is_not_winter(text):
    """«Новый сет» просят, чтобы было новое: Jingle Bells в нём — не ответ."""
    assert match_row(text) is None


def test_unknown_theme_is_pool_not_a_fake_theme():
    """Пул без находок (#6884 Б5): весь ``HOOK_POOL`` и ``WIDE_POOL_HOOKS`` мелодий широкого пула вперемешку."""
    prof = seeded_profile("бухгалтерский отчёт")
    assert prof.row is None and prof.source == "pool" and prof.theme_hooks == ()
    assert len(prof.hook_ids) == len(set(prof.hook_ids)) == POOL_HOOKS == len(HOOK_POOL) + WIDE_POOL_HOOKS
    assert set(HOOK_POOL) <= set(prof.hook_ids) <= set(HOOK_POOL) | set(WIDE_POOL)
    assert prof.hook_ids[:len(HOOK_POOL)] != HOOK_POOL, "вперемешку, а не 21 первыми"
    lo, hi = kn.STYLES["club"].bpm
    assert lo <= prof.bpm <= hi and prof.mode in kn.STYLES["club"].modes


def test_profile_is_deterministic_and_case_insensitive():
    assert seeded_profile("Космос") == seeded_profile("  космос ")
    assert len({seeded_profile(t).bpm for t in ("космос", "космос 2", "космос 3", "космос 4", "космос 5")}) > 1


def test_theme_windows_inside_club_window():
    lo, hi = kn.STYLES["club"].bpm
    for name, row in kn.THEMES.items():
        assert lo <= row.bpm[0] <= row.bpm[1] <= hi, name
        assert row.mode in kn.SCALES and len(row.hooks) >= 3, name


SRC = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    if not (SRC / "rob_box_mcp_tools").is_dir():
        pytest.skip("нет src/rob_box_mcp_tools рядом с пакетом")
    if str(SRC / "rob_box_mcp_tools") not in sys.path:
        sys.path.append(str(SRC / "rob_box_mcp_tools"))
    from rob_box_mcp_tools.core.rtttl_library import RtttlLibrary
    return RtttlLibrary(db_path=str(tmp_path_factory.mktemp("rtttl") / "voice_memory.db"))


def _melodies(library, ids):
    out = {}
    for melody_id in ids:
        rec = library.get(melody_id)
        assert rec is not None and rec["name"] == melody_id, f"{melody_id} нет в архиве"
        out[melody_id] = rec["rtttl"]
    return out


@pytest.mark.parametrize("row", [*kn.THEMES, None])
def test_theme_hooks_exist_in_the_local_library_and_sound(library, row):
    """Хук темы — из локальной библиотеки на любой тонике сета (было 0/14), и не одна и та же мелодия подряд."""
    text = next((t for t, r in THEMES.items() if r == row), "без темы")
    base = seeded_profile(text)
    hooks_ids = kn.THEMES[row].hooks if row else base.hook_ids
    melodies = _melodies(library, hooks_ids)
    for root in range(12):
        prof = base.__class__(**{**base.__dict__, "root": root})
        first = compose_p(prof, 1, set_seed=root, melodies=melodies)
        assert first.hook is not None and first.hook.source in hooks_ids, (row, root)
        second = compose_p(prof, 2, set_seed=root, melodies=melodies, history=[track_history(first)])
        assert second.hook is not None and second.hook.source != first.hook.source, (row, root)


def test_found_melodies_are_theme_hooks_first():
    """#3399: мелодии по словам темы (поиск плеера) — хуки темы и ``source=theme``, строка таблицы — следом."""
    prof = seeded_profile("космос терминатор", found=("terminat", "theme_177"))
    assert prof.hook_ids[:2] == ("terminat", "theme_177") and prof.source == "theme"
    assert prof.theme_hooks == prof.hook_ids and set(kn.THEMES["space"].hooks) <= set(prof.hook_ids)
    alone = seeded_profile("терминатор", found=("terminat",))
    assert alone.row is None and alone.hook_ids == alone.theme_hooks == ("terminat",)


def test_wide_pool_rotates_with_the_pool_seed_and_keeps_tempo_and_key():
    """#6884 Б5: другой сет той же фразы (сид пула) — другие мелодии широкого пула; темп, тоника и лад — от темы."""
    base = seeded_profile("")
    sets = [seeded_profile("", pool_seed=seed) for seed in range(6)]
    assert all((p.bpm, p.root, p.mode) == (base.bpm, base.root, base.mode) for p in sets)
    wide = [set(p.hook_ids) - set(HOOK_POOL) for p in sets]
    assert len(set().union(*wide)) >= 3 * WIDE_POOL_HOOKS
    assert seeded_profile("", pool_seed=3) == seeded_profile("", pool_seed=3)


#: Названия, которым не место в сете без темы (ревью Штурмана #266, 0.7.224): праздник, религия, детское, гимны,
#: менестрель, кричалки клубов.
NOT_FOR_A_PARTY = (
    r"winter wonderland|chariot|god was one|vader jacob|bouwer|bob the builder|twinkle|scotland|camptown|"
    r"follow follow|hail hail|clublied|fight song|christmas|xmas|jingle|anthem|hymn|lullaby")


def test_wide_pool_is_unique_and_has_no_occasion_or_core_hooks():
    import json
    import re
    from pathlib import Path

    from rob_box_music.theme import _OCCASION_HOOKS
    assert len(WIDE_POOL) == len(set(WIDE_POOL)) >= 300
    assert not set(WIDE_POOL) & (set(HOOK_POOL) | _OCCASION_HOOKS)
    rows = json.loads((Path(kn.__file__).resolve().parent / "data" / "hook_pool_wide.json").read_text(
        encoding="utf-8"))["hooks"]
    bad = [r["title"] for r in rows if re.search(NOT_FOR_A_PARTY, f"{r['title']} {r['artist']}", re.I)]
    assert not bad, bad


def test_wide_pool_melodies_are_in_the_local_library(library):
    """Каждая мелодия широкого пула — в архиве движка (``RtttlLibrary``), как её откроет плеер."""
    assert len(_melodies(library, WIDE_POOL)) == len(WIDE_POOL)


def test_unknown_themes_get_different_pools():
    pools = {seeded_profile(t).hook_ids for t in ("Angine de Poitrine", "бухгалтерский отчёт", "лес", "завод")}
    assert len(pools) == 4
