"""Аудит 07.10 Ф1 (#3529): гармония под ЗВУЧАЩУЮ мелодию каждой секции — одна гармонизация Витерби по выученной
таблице переходов с эмиссией «доля мелодии в тонах аккорда, сильные доли с весом» (``knowledge.HOOK_HARMONY``).

Проверяется поведение (какие аккорды под какой мелодией), а не числа таблиц: аккорд на такт, петля длиной в хук,
build и break — петля хука по его фразам (#6883 Г6), b9 на сильной доле штрафуется, уменьшённое — только vii° → I, бас не
стоит на тритоне. Матрица — маленькая (тесты быстрые); полная матрица 1200 треков — скрипт аудита
``scripts/music/research/arranger_theory_audit.py notes``.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import replace

import pytest

from melodies import LONG, MELODIES, profile
from rob_box_music import knowledge as kn
from rob_box_music.arrange import bass, compose as cp, harmony, hook as hooks
from rob_box_music.model import BEATS_PER_BAR, Hook, Key, PitchEvent, validate
from rob_box_music.set_plan import seeded_plan
from rob_box_music.theme import seeded_profile

C = Key(0, "major")
A_MINOR = Key(9, "minor")


def bar(*notes, start=0.0):
    """Ноты такта четвертями (``None`` — пауза) от доли ``start``."""
    return [PitchEvent(m, start + i, 1.0, 2) for i, m in enumerate(notes) if m is not None]


# ── Витерби: эмиссия под звучащую мелодию ──────────────────────────────────────────────────────────────────────

def test_strong_beats_weigh_more_than_weak_ones():
    """Такт E F G A: ноты сильных долей (E, G) — тоны I, слабых (F, A) — тоны IV; при равной длительности побеждает
    аккорд сильных долей."""
    got = harmony.viterbi(C, bar(64, 65, 67, 69), 4.0, 1)
    assert got == (0,)


def test_b9_on_a_strong_beat_is_avoided():
    """Минор, вводный тон G# на сильных долях: натуральная v (E G B) даёт малую нону G#/G — слот берёт мажорную V
    (E G# B, ``knowledge.DEGREE_QUALITIES``, аудит Ф2), в ней вводный тон — тон аккорда."""
    notes = bar(71, 76, 80, 76)
    got = harmony.qualify(A_MINOR, notes, 4.0, harmony.viterbi(A_MINOR, notes, 4.0, 1))
    assert got == (harmony.ChordSym(4, "maj"),)
    assert harmony.strong_b9(A_MINOR, notes, 4) and not harmony.strong_b9(A_MINOR, notes, got[0])


def test_natural_minor_melody_keeps_the_minor_dominant():
    """Мелодия натурального минора (G, не G#) над ступенью 4 — диатоническая v: гармонический V только там, где его
    просит мелодия (ничья — диатоническое качество)."""
    notes = bar(71, 76, 79, 76)
    assert harmony.qualify(A_MINOR, notes, 4.0, (4,)) == (harmony.ChordSym(4, "min"),)
    assert harmony.qualify(A_MINOR, bar(71, 76, 71, 76), 4.0, (4,)) == (harmony.ChordSym(4, "min"),)


def test_harmonic_dominant_before_the_tonic_is_major():
    """#3550 Г4: в миноре V перед i — мажорная (E G# B), даже если хук вводного тона не поёт (мотив, натуральный
    минор); без ``dominant`` — прежняя диатоническая v. Мелодия V-такта — B и E, тоны обоих качеств."""
    notes = bar(71, 76, 71, 76) + bar(69, 72, 76, 72, start=4)
    assert harmony.qualify(A_MINOR, notes, 4.0, (4, 0)) == (harmony.ChordSym(4, "min"), harmony.ChordSym(0, "min"))
    assert harmony.qualify(A_MINOR, notes, 4.0, (4, 0), dominant=True) == (harmony.ChordSym(4, "maj"),
                                                                            harmony.ChordSym(0, "min"))


def test_harmonic_dominant_keeps_v_where_the_melody_sings_the_natural_seventh():
    """Натуральная VII (G) мелодии на сильной доле V-такта — вводный тон G# дал бы с ней малую секунду: v остаётся."""
    notes = bar(79, 76, 71, 76) + bar(69, 72, 76, 72, start=4)
    assert harmony.qualify(A_MINOR, notes, 4.0, (4, 0), dominant=True)[0] == harmony.ChordSym(4, "min")


def test_harmonic_dominant_only_before_the_tonic_and_not_over_the_author():
    """V не перед i (V–iv), аккорд автора (закреплённый слот) и мажор — без изменений; в петле (``ring``) за последним
    слотом идёт первый."""
    v_bar = bar(71, 76, 71, 76)
    iv_bar = bar(74, 77, 81, 77, start=4)
    i_bar = bar(69, 72, 76, 72, start=4)
    v_min = harmony.ChordSym(4, "min")
    assert harmony.qualify(A_MINOR, v_bar + iv_bar, 4.0, (4, 3), dominant=True)[0] == v_min
    assert harmony.qualify(A_MINOR, v_bar + i_bar, 4.0, (4, 0), fixed=(v_min,), dominant=True)[0] == v_min
    loop = bar(69, 72, 76, 72) + bar(71, 76, 71, 76, start=4)
    assert harmony.qualify(A_MINOR, loop, 4.0, (0, 4), dominant=True)[1] == v_min
    assert harmony.qualify(A_MINOR, loop, 4.0, (0, 4), dominant=True, ring=True)[1] == harmony.ChordSym(4, "maj")
    c_notes = bar(67, 71, 74, 71) + bar(72, 76, 79, 76, start=4)
    assert harmony.qualify(C, c_notes, 4.0, (4, 0), dominant=True) == harmony.qualify(C, c_notes, 4.0, (4, 0))


def test_style_harmonic_dominant_flags():
    """Мажорная V — у всех стилей, кроме lo-fi (мягкая минорная v жанра)."""
    assert not kn.STYLES["lofi"].harmonic_dominant
    assert all(style.harmonic_dominant for name, style in kn.STYLES.items() if name != "lofi")


def test_chord_per_bar_follows_a_melody_that_changes_every_bar():
    """Слот — такт (``HOOK_HARMONY.slot_bars``): I–IV–V–I по такту узнаются по такту."""
    notes = bar(72, 76, 79, 76) + bar(77, 81, 72, 81, start=4) + bar(79, 83, 74, 83, start=8) + bar(72, 76, 79, 72,
                                                                                                    start=12)
    assert kn.HOOK_HARMONY.slot_bars == 1
    assert harmony.viterbi(C, notes, 4.0, 4, ring=True) == (0, 3, 4, 0)


def test_unresolved_diminished_triads_are_never_chosen():
    """ii° минора, vi° дорийского, v° фригийского — не берутся даже под их собственное трезвучие."""
    for key, dim in ((A_MINOR, 1), (Key(2, "dorian"), 5), (Key(4, "phrygian"), 4)):
        assert dim in harmony.unresolved_dims(key)
        pcs = sorted(harmony.chord_pcs(kn.STYLES["club"], key, dim))
        notes = bar(*(60 + pc for pc in pcs), 60 + pcs[0])
        assert dim not in harmony.viterbi(key, notes * 1, 4.0, 1)


def test_leading_tone_triad_only_resolves_to_the_tonic():
    """vii° мажора — только перед I; последним в незамкнутой цепочке — нет."""
    vii = bar(71, 74, 77, 71)
    tonic = bar(72, 76, 79, 72, start=4)
    other = bar(69, 72, 77, 69, start=4)  # F A C — IV после vii°
    assert harmony.viterbi(C, vii, 4.0, 1) != (6,)
    with_i = harmony.viterbi(C, vii + tonic, 4.0, 2)
    assert with_i[0] != 6 or with_i[1] == 0
    assert harmony.viterbi(C, vii + other, 4.0, 2)[0] != 6


def test_ring_path_scores_the_way_back_to_the_first_chord():
    paths = harmony.paths(C, bar(72, 76, 79, 76) + bar(79, 83, 74, 83, start=4), 4.0, 2, ring=True)
    assert [p for _s, p in paths][0] == (0, 4)
    assert len({p[0] for _s, p in paths}) == len(paths), "по одному пути на каждую первую ступень"


def test_a13_cap_takes_the_next_path_when_the_best_is_played_out():
    notes = bar(72, 76, 79, 76) + bar(79, 83, 74, 83, start=4)
    best = harmony.melody_progression(C, notes, 4.0, 2, ring=True)
    recent = [harmony.progression_name(best)] * harmony.PROGRESSION_CAP
    assert harmony.melody_progression(C, notes, 4.0, 2, ring=True, recent=recent) != best


# ── трек: секции развития и петля ─────────────────────────────────────────────────────────────────────────────

def _sections(track):
    start = 0
    for sec in track.form.sections:
        yield start, sec
        start += sec.bars


def _degrees(track, name):
    return [c.degree for c in track.harmony.progression[name]]


@pytest.fixture(scope="module")
def tracks():
    out = []
    for style in ("club", "rave", "synthwave"):
        for seed in range(2):
            prof = replace(profile(hooks=tuple(MELODIES)), style=style)
            plan = seeded_plan(prof, seed)
            history = []
            for no in (1, 2):
                track = cp.compose(plan, no, melodies=MELODIES, history=history)
                validate(track)
                out.append(track)
    return out


def test_harmony_is_a_chord_per_bar_of_every_section(tracks):
    for track in tracks:
        for _start, sec in _sections(track):
            assert len(track.harmony.progression[sec.name]) == sec.bars


def _phrase_sections(track):
    """(секция, её ступени по тактам, петля хука по тактам, фразы хука в ней) — секции, где хук звучит фразами."""
    loop = [int(d) for d in track.history_key.progression.split("-")]
    for _start, sec in _sections(track):
        layout = hooks.phrases(track.hook, sec.name, sec.bars) if track.hook else ()
        if layout:
            yield sec, _degrees(track, sec.name), loop, layout


def test_build_and_break_play_the_hook_loop_under_its_phrases(tracks):
    """#6883 Г6 (ревью аранжировщика 22.12): под фразой хука в build и break — та же петля, что в дропе, от начала
    фразы; в брейке хук вдвое медленнее — и аккорд петли держится вдвое дольше. Прежде build стоял педалью, а брейк
    слотами по 2 такта брал тонику: до 17 тактов одного аккорда подряд."""
    checked = 0
    for track in tracks:
        for sec, got, loop, layout in _phrase_sections(track):
            for beat, scale in layout:
                at = int(beat // BEATS_PER_BAR)
                want = [loop[int(i // scale) % len(loop)] for i in range(int(len(loop) * scale))][:sec.bars - at]
                assert got[at:at + len(want)] == want, (sec.name, got, loop, layout)
                checked += 1
            assert len(set(got)) > 1 or len(set(loop)) == 1, (sec.name, got, loop)
    assert checked


def test_build_leads_into_the_drop_with_the_end_of_the_loop(tracks):
    """#6883 Г6: такт паузы перед дропом (после последней фразы build) — конец петли: в дроп ведёт тот же ход, что
    внутри петли, а не повтор её первого аккорда."""
    checked = 0
    for track in tracks:
        for sec, got, loop, layout in _phrase_sections(track):
            beat, scale = layout[-1]
            end = int(beat // BEATS_PER_BAR) + len(loop) * int(scale)
            for bar_no in range(end, sec.bars):
                assert got[bar_no] == loop[(bar_no - sec.bars) % len(loop)], (sec.name, got, loop, layout)
                checked += 1
    assert checked


def test_loop_is_as_long_as_the_hook_so_both_halves_of_the_drop_match(tracks):
    """Аудит П2: хук в 4 такта над петлёй в 8 тактов шёл во второй половине на чужие аккорды. Петля = хук."""
    for track in tracks:
        loop = [int(d) for d in track.history_key.progression.split("-")]
        assert len(loop) * kn.HOOK_HARMONY.slot_bars == track.hook.bars if track.hook else len(loop) >= 1
        drop = _degrees(track, "drop")[track.hook.theme_bars if track.hook else 0:]
        assert drop == [loop[i % len(loop)] for i in range(len(drop))]


def test_drop2_thirds_get_a_chord_without_b9_where_one_exists(tracks):
    """drop2 — хук и терции над ним: такт, где терция дала малую нону на сильной доле, получает ступень без b9 ни в
    одном голосе, если такая есть (аудит Ф1: b9 на сильной доле в 82 % треков)."""
    checked = 0
    for track in tracks:
        start = next((b for b, sec in _sections(track) if sec.name == "drop2"), None)
        if start is None:  # форма без drop2 (short32)
            continue
        for at, chord in enumerate(track.harmony.progression["drop2"]):
            lo = (start + at) * BEATS_PER_BAR
            voices = [replace(e, beat=e.beat - lo) for e in track.parts["lead"].pitches if lo <= e.beat < lo + 4]
            clean = [d for d in range(7) if d not in harmony.diminished(track.key)
                     and not harmony.strong_b9(track.key, voices, d)]
            if clean:
                checked += 1
                assert not harmony.strong_b9(track.key, voices, chord.degree), (start + at, chord.degree, clean)
    assert checked


def test_pad_voice_leading_stays_close_across_the_whole_track(tracks):
    for track in tracks:
        chords = [c for name in [s.name for _b, s in _sections(track)] for c in track.harmony.progression[name]]
        leaps = [max(abs(x - y) for x, y in zip(sorted(a.voicing), sorted(b.voicing))) for a, b in zip(chords, chords[1:])]
        assert max(leaps) <= 7


def _strong_ct(notes, degrees, slot_bars, style, key):
    """Доля нот сильных долей (1 и 3) в тонах аккорда петли ``degrees`` (аккорд держится ``slot_bars`` тактов)."""
    hits = [e.midi % 12 in harmony.chord_pcs(style, key, degrees[int(e.beat // (slot_bars * BEATS_PER_BAR)) % len(degrees)])
            for e in notes if e.beat % 2 == 0]
    return sum(hits) / len(hits)


def test_melody_on_strong_beats_is_in_the_chord_more_often_than_under_style_templates(tracks):
    """Аудит П1: шаблон стиля на 2 такта (как было, ``fit_progression``) против гармонии под хук — на каждом хуке
    лучше на 0.08, в среднем на 0.1 (матрица аудита: 0.51 → цель ≥ 0.70 — скриптом аудита).

    Известный равный случай — хук ``short`` (#3550: сид трека с ключом стиля взял его в выборку): бег 16-ми, на долях
    1 и 3 всего три ноты (E, E, A); в E minor шаблон i–iv–VII–III уже ставит под две из них тон аккорда, Витерби — тоже
    две (2/3 = 2/3), третья — проходящая, третьей ноте аккорд не выбрать без потери двух других. Выигрыша быть не
    может; проверяется, что гармония под хук не хуже. Порог +0.08 — на всех остальных хуках."""
    pairs, equal = [], []
    for track in tracks:
        style = kn.STYLES[track.style]
        loop = [int(d) for d in track.history_key.progression.split("-")]
        old = harmony.fit_progression(style, track.key, track.hook.notes, 2 * BEATS_PER_BAR, random.Random(0))
        pair = (_strong_ct(track.hook.notes, loop, kn.HOOK_HARMONY.slot_bars, style, track.key),
                _strong_ct(track.hook.notes, old, 2, style, track.key))
        (equal if track.hook.source == "short" else pairs).append(pair)
    assert len(pairs) >= 8, "выборка хуков с выигрышем мала"
    assert all(new >= old + 0.08 for new, old in pairs), pairs
    assert all(new >= old for new, old in equal), equal
    assert statistics.mean(new - old for new, old in pairs) >= 0.1, pairs


def test_no_tritone_in_the_bass_on_a_diminished_triad():
    style = kn.STYLES["club"]
    pcs = harmony.chord_pcs(style, C, 6)  # B D F
    notes = bass.bar_notes(pcs[0], pcs[2], style.registers["bass"])
    assert {n % 12 for n in notes} == {pcs[0]}
    figure = kn.BASS_FIGURES["offbeat"]
    tones = {0: bass.BassTone(bass.ANCHORS["fifth"])}
    got = bass.figure_bass(figure, [(0, pcs)], style.registers["bass"], tones)
    assert all((e.midi - pcs[0]) % 12 != bass.TRITONE for e in got)


def test_rtttl_theme_track_has_no_unresolved_diminished_chord():
    prof = seeded_profile("космос", "rave")
    plan = seeded_plan(prof, 0)
    track = cp.compose(plan, 1, melodies={"long": LONG, **MELODIES})
    banned = harmony.unresolved_dims(track.key)
    assert not any(c.degree in banned for chords in track.harmony.progression.values() for c in chords)


def test_hook_without_theme_keeps_working_when_the_section_melody_is_silent():
    """Секция развития без нот (хук из одной ноты в конце) — гармония по таблице, не падение."""
    hook = Hook(tuple(bar(None, None, None, 72, start=12)), 4, None)
    spec = cp.form_spec(kn.STYLES["club"], "club48")
    fixed = cp.melody_harmonizer(kn.STYLES["club"], C, (), random.Random(0))
    arranged = cp._arrange(kn.STYLES["club"], spec, hook, C, "blip", fixed)
    assert len(arranged.chords) == sum(bars for _n, bars, _e, _r in spec)


def test_style_hook_harmony_changes_chords_more_often_for_jazz_and_lofi():
    """#6883 Г1: у джаза и lo-fi аккорд держится реже (``CHANGES_HOOK_HARMONY.hold_p`` < общего) — под мелодию на
    тонах i и V петля из четырёх тактов меняет аккорды, а не стоит на i; у остальных стилей числа общие."""
    assert kn.STYLES["jazz"].hook_harmony is kn.CHANGES_HOOK_HARMONY is kn.STYLES["lofi"].hook_harmony
    assert kn.CHANGES_HOOK_HARMONY.hold_p < kn.HOOK_HARMONY.hold_p
    assert all(kn.STYLES[s].hook_harmony is None for s in ("club", "rave", "synthwave", "chiptune", "breaks", "dnb"))
    # ля минор: при общих числах — i на все четыре такта, у джаза/lo-fi — i–V–i–V (найдено перебором мелодий)
    notes = (bar(69, 72, 72, 72) + bar(76, 76, 69, 74, start=4) + bar(72, 69, 79, 69, start=8)
             + bar(79, 72, 69, 76, start=12))
    assert harmony.viterbi(A_MINOR, notes, 4.0, 4, ring=True) == (0, 0, 0, 0)
    assert harmony.viterbi(A_MINOR, notes, 4.0, 4, ring=True, hh=kn.CHANGES_HOOK_HARMONY) == (0, 4, 0, 4)


def test_path_score_is_the_viterbi_measure_and_min_loop_chords_varies_the_loop():
    """#6883 Г2: ``path_score`` — та же оценка, что у Витерби (лучший путь — та же сумма); ``min_chords`` 3 у петли из 4
    слотов даёт ≥ 3 разных ступени, если такой кандидат есть (пути Витерби или петли стиля с поворотами), а без правила
    ничего не меняет. Стили: jazz, lofi, rock, synthwave — 3, остальные — без правила."""
    # до мажор, мелодия из перебора: без правила — ii на все четыре такта, с правилом — I ii ii V (петля джаза)
    notes = (bar(65, 71, 60, 67) + bar(62, 72, 65, 72, start=4) + bar(65, 62, 71, 64, start=8)
             + bar(65, 67, 62, 64, start=12))
    loops = kn.STYLES["jazz"].progressions
    best_score, best = harmony.paths(C, notes, 4.0, 4, ring=True, progressions=loops)[0]
    assert harmony.path_score(C, notes, 4.0, best, ring=True, progressions=loops) == pytest.approx(best_score)
    plain = harmony.melody_progression(C, notes, 4.0, 4, ring=True, progressions=loops)
    assert plain == harmony.melody_progression(C, notes, 4.0, 4, ring=True, progressions=loops, min_chords=1)
    varied = harmony.melody_progression(C, notes, 4.0, 4, ring=True, progressions=loops, min_chords=3)
    assert plain == (1, 1, 1, 1) and varied == (0, 1, 1, 4), (plain, varied)
    assert {s for s, st in kn.STYLES.items() if st.min_loop_chords == 3} == {"jazz", "lofi", "rock", "synthwave"}
