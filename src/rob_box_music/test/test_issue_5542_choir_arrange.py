"""rob_box_project#5542: песня на голоса — ноты партитуры или рингтона → партии хора, битбокс и задания движку.

Песни здесь синтетические: каждый такт известен по построению, поэтому известно и то, что обязан спеть хор.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from rob_box_music import knowledge as kn
from rob_box_music import material as mt
from rob_box_music.arrange import choir as ch
from rob_box_music.arrange import choir_beat as cb
from rob_box_music.arrange import choir_parts as cp
from rob_box_music.arrange.song import SongMaterial
from rob_box_music.model import Key, PitchEvent
from rob_box_music.render import chimera

C, AM, F, G = (0, 4, 7), (9, 0, 4), (5, 9, 0), (7, 11, 2)
LOW, HIGH = 0, 12


def tune(*heights, per_bar=4.0, bpm=120.0, **over) -> ch.ChoirSong:
    """Песня по тактам: число — на сколько полутонов выше первой октавы поёт солист, None — солист молчит. Аккорд
    такта — по кругу до, ля минор, фа, соль; солист идёт по звукам аккорда четвертями, бас держит приму."""
    melody, bass, chords = [], [], []
    for bar, height in enumerate(heights):
        tones, start = (C, AM, F, G)[bar % 4], bar * per_bar
        chords.append((start, per_bar, tones))
        bass.append((36 + tones[0], start, per_bar))
        if height is not None:
            melody += [(60 + height + tones[step % 3], start + step, 1.0) for step in range(int(per_bar))]
    return ch.ChoirSong(bpm, per_bar, 0, "major", tuple(melody), tuple(bass), (), tuple(chords), **over)


#: Вступление, куплет, припев — 40 секунд; дальше ещё 40 секунд куплета, до него хор петь не должен.
WHOLE = (None,) * 4 + (LOW,) * 8 + (HIGH,) * 8 + (LOW,) * 20


def named(plan: ch.ChoirPlan, part: str):
    return [voice for voice in plan.voices if part in voice.name]


def pitch_classes(notes) -> set:
    return {int(note[0]) % 12 for note in notes}


# ── песня из нот ────────────────────────────────────────────────────────────────────────────────────────────────

def score(**over) -> mt.ScoreMaterial:
    melody = tuple(PitchEvent(60 + tone, float(at), 1.0, 2) for at, tone in enumerate((9, 12, 16, 12)))
    base = mt.ScoreMaterial(
        material_id="local:choir01", title="Синтетика", composer="test", source="synthetic", license="PD", meter=(4, 4),
        bpm=96, key=Key(9, "minor"), melody=melody, bass=(PitchEvent(45, 0.0, 4.0, 3),),
        chords=(mt.ChordSpan(0.0, 4.0, 9, "maj", 0),), phrases=(mt.Phrase(0, 1, "new", 3),))
    return replace(base, **over)


@pytest.mark.parametrize("meter, per_bar, pulse", [
    ((4, 4), 4.0, 1.0), ((3, 4), 3.0, 1.0), ((2, 2), 4.0, 1.0), ((6, 8), 3.0, 1.5), ((3, 8), 1.5, 1.5),
    ((12, 8), 6.0, 1.5), ((7, 8), 3.5, 1.0),
])
def test_score_meter_becomes_bar_and_pulse(meter, per_bar, pulse):
    song = ch.song_of_score(score(meter=meter))
    assert (song.per_bar, song.pulse) == (per_bar, pulse)


def test_score_without_tempo_takes_the_usual_one_of_its_meter():
    assert ch.song_of_score(score()).bpm == 96
    assert ch.song_of_score(score(bpm=None)).bpm == kn.SONG_SCORE_BPM
    assert ch.song_of_score(score(bpm=None, meter=(6, 8))).bpm == kn.SONG_METER_BPM[6, 8] == 120


def test_third_of_a_chord_is_the_one_that_sounds_not_the_label():
    """Аккорд подписан мажорным, а в нотах звучит до — это ля минор: подпевки обязаны петь до, а не до-диез."""
    assert {tones for _at, _beats, tones in ch.song_of_score(score()).chords} == {(9, 0, 4)}
    sharp = tuple(replace(event, midi=73) if event.midi == 72 else event for event in score().melody)
    assert {tones for _at, _beats, tones in ch.song_of_score(score(melody=sharp)).chords} == {(9, 1, 4)}


def test_silent_third_follows_the_key_of_the_song():
    """Пустая квинта: терции в нотах нет — она по ладу песни (соль в ля миноре — соль-си-ре)."""
    bare = score(melody=(PitchEvent(67, 0.0, 4.0, 3),), bass=(PitchEvent(43, 0.0, 4.0, 3),),
                 chords=(mt.ChordSpan(0.0, 4.0, 7, "other", 6),))
    assert ch.song_of_score(bare).chords[0][2] == (7, 11, 2)


def test_one_voice_score_gets_a_bass_from_its_chords():
    """Партитура одного голоса: бас там — та же мелодия, вдвоём её петь незачем."""
    alone = score(bass=score().melody)
    assert {note[0] for note in ch.song_of_score(alone).bass} == {36 + 9}


def test_ringtone_theme_keeps_rests_and_chords():
    material = SongMaterial("theme", "Тема", 100, 7, "minor", lead=((67, 1.0), (None, 1.0), (70, 2.0)),
                            bass=((43, 4.0),), pad=(((55, 58, 62), 4.0),), pad_sus=None, drums="", hats="")
    song = ch.song_of_theme(material)
    assert song.melody == ((67, 0.0, 1.0), (70, 2.0, 2.0))
    assert song.chords == ((0.0, 4.0, (7, 10, 2)),)
    assert (song.bpm, song.per_bar, song.tonic, song.mode, song.bars) == (100.0, 4.0, 7, "minor", 1)


def test_ringtone_in_three_four_keeps_its_bar():
    """«Синий платочек», «Школьный вальс»: 12 долей темы — четыре такта вальса, а не три такта на четыре четверти."""
    waltz = SongMaterial("waltz", "Вальс", 176, 9, "minor", lead=((69, 2.0), (72, 1.0)) * 4, bass=((45, 3.0),) * 4,
                         pad=(((57, 60, 64), 3.0),) * 4, pad_sus=None, drums="", hats="", per_bar=3.0)
    song = ch.song_of_theme(waltz)
    assert (song.per_bar, song.bars, song.phrases) == (3.0, 4, ((0, 4, 1),))
    assert [at for at, _beats, _tones in song.chords] == [0.0, 3.0, 6.0, 9.0]


# ── ноты голосов ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("body", sorted(ch.BODIES))
@pytest.mark.parametrize("base", [40, 52, 64, 76, 88])
def test_line_moves_by_whole_octaves_into_the_range_of_the_voice(body, base):
    notes = [(base + step, float(step), 1.0) for step in range(6)]
    low, high = ch.BODIES[body]
    sung = ch.sung_by(body, notes)
    assert all(low <= note[0] <= high for note in sung)
    assert len({note[0] - own[0] for note, own in zip(sung, notes)}) == 1 and (sung[0][0] - base) % 12 == 0


def test_only_the_note_the_voice_does_not_have_changes_its_octave():
    notes = [(60, 0.0, 1.0), (64, 1.0, 1.0), (67, 2.0, 1.0), (100, 3.0, 1.0)]
    assert [note[0] for note in ch.sung_by("female", notes)] == [60, 64, 67, 76]
    assert ch.sung_by("female", []) == []


def test_bass_stays_in_the_low_range_and_on_its_pitches():
    notes = [(24, 0.0, 1.0), (47, 1.0, 1.0), (72, 2.0, 1.0)]
    low, high = ch.BASS_RANGE
    sung = ch.bass_notes(notes)
    assert all(low <= note[0] <= high for note in sung)
    assert [note[0] % 12 for note in sung] == [0, 11, 0]


def test_pads_sing_the_chord_and_leave_the_solo_its_note():
    song = tune(LOW, LOW, LOW, LOW)
    solo = [(72, 0.0, 16.0, ch.OOH)]  # солист держит до — в трёх аккордах из четырёх оно есть
    held = ch.pads(song, 0, 16, "female", ch.OOH, 72, solo)
    assert [note[1] for note in held] == [0, 4, 8, 12]
    assert all(int(note[0]) % 12 in tones for note, (_at, _beats, tones) in zip(held, song.chords))
    assert 0 not in pitch_classes(held)


def test_short_note_before_a_rest_is_sung_longer_but_not_over_the_next_one():
    words = ch.scat_words([(60, 0.0, 0.25), (62, 1.0, 0.25), (64, 1.25, 0.25), (65, 1.5, 2.0)])
    assert [sound.text for *_note, sound in words] == ["dum", "da", "bah", "nah"]
    assert 0.25 < words[0][2] <= 1.0
    assert words[1][2] == words[2][2] == 0.25


# ── битбокс ─────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("meter, steps", [((4, 4), 16), ((3, 4), 12), ((2, 4), 8), ((5, 4), 20), ((6, 8), 12),
                                          ((9, 8), 18), ((12, 8), 24), ((3, 8), 6)])
def test_beat_fills_the_bar_of_any_meter_exactly(meter, steps):
    """Шаг движка — шестнадцатая его темпа: рисунок такта обязан звучать ровно такт песни."""
    song = ch.song_of_score(score(meter=meter))
    for beat in cb.beat_bar(song, 0, "groove", "ticks"):
        assert (beat.steps, len(beat.pattern.split())) == (steps, steps)
        assert beat.steps * 15.0 / cb.engine_bpm(song, beat.steps) == pytest.approx(cb.bar_seconds(song))


@pytest.mark.parametrize("meter", [(5, 8), (7, 8), (11, 8), (9, 16)])
def test_beat_keeps_silent_where_pulses_do_not_fit_the_bar(meter):
    song = ch.song_of_score(score(meter=meter))
    assert not cb.has_beat(song)
    assert cb.beat_bar(song, 0, "groove", "ticks") == []


def test_two_quarter_bars_share_the_whole_pattern():
    song = ch.song_of_score(score(meter=(2, 4)))
    halves = [cb.fitted(cb.KIT["groove"], song, turn)[0] for turn in (0, 1, 2)]
    assert " ".join(halves[:2]) == cb.KIT["groove"].replace("| ", "")
    assert halves[2] == halves[0]


def test_every_pattern_has_four_groups_of_four():
    for table in (cb.KIT, cb.HATS):
        assert all([len(group.split()) for group in pattern.split("|")] == [4] * 4 for pattern in table.values())


# ── тема проходами ──────────────────────────────────────────────────────────────────────────────────────────────

def test_short_theme_goes_in_passes_and_repeats_are_sung_once():
    song = tune(LOW, LOW, LOW, LOW)  # 8 секунд: четыре прохода
    plan = cp.arrange_choir(song)
    assert plan.bars == 16
    assert [voice.at for voice in named(plan, "_bass")][:4] == [0, 16, 32, 48]
    assert len({voice.clip for voice in named(plan, "_bass")} - {named(plan, "final_bass")[0].clip}) == 1
    notes = [job for job in chimera.plan_jobs(plan).values() if job.kind == "notes"]
    assert len(notes) < len(plan.voices)


def test_theme_break_has_no_solo_and_the_last_pass_has_everyone():
    plan = cp.arrange_choir(tune(LOW, LOW, LOW, LOW))
    assert not [voice for voice in plan.voices if voice.name.startswith("break") and voice.group == "lead"]
    loud = {voice.name.split("_", 1)[1] for voice in plan.voices if voice.name.startswith("loud")}
    assert loud == {"bass", "woman", "man", "under", "child", "open_women", "open_men"}


def test_theme_without_bass_and_chords_is_still_sung():
    plan = cp.arrange_choir(replace(tune(LOW, LOW, LOW, LOW), bass=(), chords=()))
    assert all(voice.clip.notes for voice in plan.voices)
    assert named(plan, "_man") and not named(plan, "hum") and not named(plan, "quiet0_bass")


def test_second_voice_sings_the_chord_below_the_solo():
    song = tune(LOW, LOW, LOW, LOW)
    for (midi, at, _beats), (under, begin, _long) in zip(song.melody, cp.harmony(song, song.melody)):
        assert begin == at and 3 <= midi - under <= 9
        assert under % 12 in song.chords[int(at // 4)][2]


# ── партитура кусками ───────────────────────────────────────────────────────────────────────────────────────────

def test_score_grows_from_the_intro_to_the_chorus_and_stops_after_it():
    song = tune(*WHOLE)
    assert cp.cut_at(song, cp.lead_of(song), 45.0) == 20
    kinds = [(part.kind, part.first, part.last) for part in cp.sections_of(song, cp.lead_of(song), 20)]
    assert kinds == [("intro", 0, 4), ("quiet", 4, 8), ("build", 8, 12), ("loud", 12, 20)]


def test_score_is_cut_on_a_phrase_border():
    song = tune(*WHOLE, phrases=((0, 9, 1), (9, 9, 1), (18, 22, 1)))
    assert cp.cut_at(song, cp.lead_of(song), 45.0) == 18


def test_a_border_too_early_does_not_make_the_song_a_scrap():
    """Девять тактов — 18 секунд: такой кусок песней не назовёшь, поётся до положенных сорока пяти."""
    song = tune(*(LOW,) * 40, phrases=((0, 9, 1), (9, 31, 1)))
    assert cp.cut_at(song, cp.lead_of(song), 45.0) == 22


@pytest.mark.parametrize("tail", [12, 17])
def test_song_that_fits_the_limit_is_sung_to_its_last_note(tail):
    """«День Победы», «Прощание славянки»: громкая середина — ещё не конец песни."""
    song = tune(*WHOLE[:20], *(LOW,) * tail)  # 64 и 74 секунды: громкий кусок кончается на сороковой
    plan = cp.arrange_choir(song)
    assert plan.bars == song.bars == 20 + tail
    assert plan.voices[-1].at == song.bars * song.per_bar


@pytest.mark.parametrize("per_bar, bpm, bars", [(4.0, 120.0, 2), (3.0, 120.0, 2), (3.0, 180.0, 4),
                                                (2.0, 60.0, 4)])
def test_soloist_of_a_fast_waltz_keeps_the_line_longer_than_two_bars(per_bar, bpm, bars):
    """Такт вальса на 180 ударов длится секунду: два такта — солист не успевает допеть и слова."""
    song = tune(*((LOW,) * 4 + (HIGH,) * 4) * 4, per_bar=per_bar, bpm=bpm)
    parts = cp.sections_of(song, cp.lead_of(song), song.bars)
    assert min(part.last - part.first for part in parts) == bars
    assert all(part.first % bars == 0 for part in parts)


def test_quiet_tail_still_ends_with_the_whole_choir():
    song = tune(*(HIGH,) * 4, *(LOW,) * 12)
    parts = cp.sections_of(song, cp.lead_of(song), 16)
    assert parts[-1].kind == "loud" and parts[-2].kind == "build"
    assert [part.first for part in parts[1:]] == [part.last for part in parts[:-1]]


def test_solo_moves_from_the_man_to_the_woman_in_the_chorus():
    plan = cp.arrange_choir(tune(*WHOLE))
    solos = {voice.name: voice.clip.body for voice in plan.voices if voice.group == "lead"}
    assert solos == {"quiet4_solo": "male", "build8_solo": "male", "loud12_solo": "female", "final_solo": "female"}


def test_every_note_of_the_solo_is_sung_once_and_in_place():
    song = tune(*WHOLE)
    plan = cp.arrange_choir(song)
    sung = sorted((voice.at + note[1], int(note[0]) % 12) for voice in plan.voices
                  if voice.group == "lead" and not voice.name.startswith("final") for note in voice.clip.notes)
    assert sung == [(at, midi % 12) for midi, at, _beats in song.melody if at < plan.bars * song.per_bar]


def test_late_solo_does_not_make_the_listener_wait():
    song = tune(*(None,) * 12, *(LOW,) * 8, *(HIGH,) * 8)
    first = cp.late_start(song, cp.lead_of(song))
    assert first == 8
    assert cp.from_bar(song, first).melody[0][1] == 16.0
    assert cp.late_start(tune(*WHOLE), cp.lead_of(tune(*WHOLE))) == 0


def test_melody_covers_a_long_rest_of_the_leading_part():
    song = tune(*(LOW,) * 12)
    part = tuple(note for note in song.melody if not 16 <= note[1] < 32)  # партия молчит четыре такта
    assert cp.lead_of(replace(song, lead=part)) == list(song.melody)


def test_solo_does_not_fall_to_the_accompaniment_heard_in_a_rest():
    """В паузе мелодии слышен бас — солист его не поёт. А мелодию, которая вся внизу, поёт: «В пещере горного короля»."""
    song = tune(*(LOW,) * 4, *(HIGH + 12,) * 4)
    assert cp.lead_of(song) == list(song.melody)
    rest = replace(song, melody=tuple((36, at, beats) if at == 21.0 else (midi, at, beats)
                                      for midi, at, beats in song.melody))
    assert cp.lead_of(rest) == [note for note in song.melody if note[1] != 21.0]


def test_part_of_the_score_that_plays_its_own_line_is_heard():
    song = tune(*WHOLE)
    own = tuple((midi + 5, at, beats) for midi, at, beats in song.melody)
    plan = cp.arrange_choir(replace(song, lines=(song.melody, own)))
    assert named(plan, "quiet4_line0")
    assert not named(cp.arrange_choir(replace(song, lines=(song.melody,))), "quiet4_line0")


# ── кто ведёт партитуру ─────────────────────────────────────────────────────────────────────────────────────────

THEME = (0, 4, 7, 12, 9, 5, 7, 4, 2, 5, 4, 0, 7, 9, 11, 12)


def played(tones, start: float = 0.0):
    return tuple(PitchEvent(tone, start + at, 1.0, 2) for at, tone in enumerate(tones))


def duet(low, high, **over) -> mt.ScoreMaterial:
    """Две партии: ``part:0`` — нижняя, ``part:1`` — верхняя, и общая мелодия — её ноты."""
    return score(melody=high, voices=(mt.PartVoice("part:0", low), mt.PartVoice("part:1", high)), **over)


def led(material, *references):
    """Высоты ведущего голоса и такт темы."""
    song = ch.song_of_score(material, references=references)
    return [note[0] for note in cp.lead_of(song)], song.theme_bar


LOWER = played([60 + tone for tone in THEME] * 2)  # тема, восемь тактов
UPPER = played([79, 81] * 16)  # свой рисунок над ней


def test_the_first_part_leads_the_song_and_not_the_one_that_plays_above():
    """Greensleeves, Silent Night: тему ведёт первая партия, а сверху играет подголосок — хор пел его."""
    assert led(duet(LOWER, UPPER)) == ([event.midi for event in LOWER], 0)


def test_what_plays_above_the_leading_part_is_sung_under_it():
    """Верхнюю партию материал отдельно не хранит: она и есть его мелодия. Хор поёт её подголоском."""
    song = ch.song_of_score(score(melody=UPPER, voices=(mt.PartVoice("part:0", LOWER),), bpm=60))
    second = named(cp.arrange_choir(song), "line0")
    assert second and {int(note[0]) % 12 for note in second[0].clip.notes} == {79 % 12, 81 % 12}


@pytest.mark.parametrize("bars, leads", [(3, UPPER), (4, LOWER)])
def test_the_first_part_that_is_mostly_silent_does_not_lead(bars, leads):
    assert led(duet(LOWER[:4 * bars], UPPER))[0][:8] == [event.midi for event in leads[:8]]


def test_a_tune_written_for_two_hands_in_turn_is_sung_whole():
    """«Old MacDonald» для начинающих: рука играет свою половину мелодии, и хор пел «ми-ми-ре-ре-до»."""
    whole = LOWER
    hands = (tuple(event for event in whole if event.beat % 4 < 2), tuple(event for event in whole if event.beat % 4 >= 2))
    material = score(melody=whole, bass=whole, voices=(mt.PartVoice("part:0", hands[0]), mt.PartVoice("part:1", hands[1])))
    assert led(material) == ([event.midi for event in whole], 0)
    assert led(replace(material, bass=score().bass))[0] == [event.midi for event in hands[0]]  # с аккомпанементом — не так


def test_the_line_with_a_singer_leads_whatever_the_first_part_plays():
    voice = tuple(replace(event, midi=event.midi - 7) for event in UPPER)
    singer = mt.SungPart("part:2", "Voice", (PitchEvent(67, -1.0, 1.0, 1), *voice))
    assert led(duet(LOWER, UPPER, sung=(singer,)))[0] == [67, *(event.midi for event in voice)]


NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")


def rung(tones) -> str:
    """Рингтон с этими нотами."""
    return "T:d=4,o=5,b=120:" + ",".join(f"{NAMES[tone % 12]}{5 + tone // 12}" for tone in tones)


def test_the_ringtone_of_the_song_names_the_voice_and_the_bar_of_the_theme():
    ringtone, strange = rung(THEME), rung([*range(12), *range(11, -1, -1)])
    theme = played([72 + tone for tone in THEME], 8.0)
    high = (*played([79, 81] * 4), *theme)  # два такта вступления, дальше тема
    material = duet(played([60, 55] * 12), high)
    assert led(material, ringtone) == ([event.midi for event in high], 2)
    assert led(material) == led(material, strange) == ([60, 55] * 12, 0)
    assert ch.lead_voice(replace(material, voices=material.voices[:1]), [ringtone]) == ((), 2)  # тема — в мелодии


def test_the_theme_starts_where_it_is_heard_for_the_first_time():
    """«Silent Night» на 86 тактов: точнее всего рингтон лёг на третий куплет, а петь надо с первого."""
    rough = [72 + tone for tone in (*THEME[:9], THEME[9] + 1, *THEME[10:])]  # одна нота другая
    high = played([79, 81] * 4 + rough + [79, 81] * 4 + [72 + tone for tone in THEME])
    assert ch.lead_voice(score(melody=high), [rung(THEME)]) == ((), 2)


@pytest.mark.parametrize("bpm, bars", [(240.0, 8), (120.0, 4), (96.0, 4), (80.0, 2), (30.0, 1)])
def test_what_is_left_of_a_long_intro_is_a_whole_phrase(bpm, bars):
    song = tune(*(None,) * 16, *(LOW,) * 8, bpm=bpm)
    assert cp.late_start(song, cp.lead_of(song)) == 16 - bars


def test_long_song_is_sung_from_just_before_its_theme():
    """Из длинной песни поётся кусок. Тема дальше двенадцати секунд — он начинается за четыре такта до неё."""
    song = replace(tune(*WHOLE), theme_bar=20)
    assert song.seconds(song.bars) > cp.LONGEST_SECONDS
    lead = cp.lead_of(song)
    assert cp.late_start(song, lead) == 16
    assert [cp.late_start(replace(song, theme_bar=bar), lead) for bar in (6, 8)] == [0, 4]
    # «Токката и фуга»: рингтон узнан в последних тактах — от них до конца 16 секунд, и поётся песня с начала
    assert [cp.late_start(replace(song, theme_bar=bar), lead) for bar in (27, 32)] == [23, 0]
    assert (cp.from_bar(song, 16).theme_bar, cp.arrange_choir(song).song.bars) == (4, 24)
    short = tune(*WHOLE[:30])
    assert cp.late_start(replace(short, theme_bar=20), cp.lead_of(short)) == 0


def test_passes_of_a_short_score_sing_the_leading_voice():
    song = tune(LOW, LOW, LOW, LOW)
    lead = tuple((midi + 4, at, beats) for midi, at, beats in song.melody)
    plan = cp.arrange_choir(replace(song, lead=lead))
    assert solo_of(plan)[:4] == [(at, midi % 12) for midi, at, _beats in lead[:4]]


# ── стили и конец ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("genres, bpm, style", [
    ("rock-pop", 120, "guitars"), ("Pop, Rock", 120, "guitars"), ("classical", 120, "hall"), ("pop", 120, "band"),
    ("", 0, "band"), ("rock", 50, "hall"),
])
def test_style_comes_from_the_genre_and_the_tempo(genres, bpm, style):
    assert cp.choir_style(genres, bpm) == style


def test_styles_differ_in_guitars_and_beatbox():
    plans = {style: cp.arrange_choir(tune(*WHOLE), style) for style in cp.STYLES}
    amplified = {style: any(voice.group.startswith("amp") for voice in plan.voices) for style, plan in plans.items()}
    assert amplified == {"band": False, "guitars": True, "hall": False}
    assert {style: bool(plan.beats) for style, plan in plans.items()} == {"band": True, "guitars": True, "hall": False}


@pytest.mark.parametrize("heights", [(LOW,) * 4, WHOLE], ids=["тема", "партитура"])
def test_solo_in_the_hall_sings_la(heights):
    solos = [voice for voice in cp.arrange_choir(tune(*heights), "hall").voices if voice.group == "lead"]
    assert {note[3] for voice in solos for note in voice.clip.notes} == {ch.LA}


@pytest.mark.parametrize("heights", [(LOW,) * 4, WHOLE])
@pytest.mark.parametrize("style", cp.STYLES)
def test_song_ends_with_one_common_chord_after_the_last_bar(heights, style):
    plan = cp.arrange_choir(tune(*heights), style)
    last = named(plan, "final_")
    assert {voice.at for voice in last} == {plan.bars * 4.0}
    assert max(voice.at for voice in plan.voices) == plan.bars * 4.0
    assert pitch_classes(note for voice in last for note in voice.clip.notes) <= set(C)
    assert plan.beats_total == (plan.bars + 1) * 4


@pytest.mark.parametrize("tonic", range(12))
def test_last_chord_is_singable_in_any_key(tonic):
    top = tuple((79, float(step), 1.0) for step in range(16))  # солистка кончает у верха своего голоса
    for voice in named(cp.arrange_choir(replace(tune(*(HIGH,) * 4), tonic=tonic, melody=top)), "final_"):
        low, high = ch.BODIES[voice.clip.body]
        assert all(low <= note[0] <= high for note in voice.clip.notes), voice.name


@pytest.mark.parametrize("mode, chords, third", [
    ("minor", (), 0), ("major", (), 1),
    ("minor", ((0.0, 8.0, (9, 1, 4)), (8.0, 8.0, (4, 8, 11))), 1),
], ids=["минор без аккордов", "мажор без аккордов", "минор с мажорной тоникой"])
def test_last_chord_has_the_third_of_the_home_chord(mode, chords, third):
    """Терция конца — из тонического трезвучия песни, а не из аккорда, на котором она оборвалась."""
    song = replace(tune(LOW, LOW, LOW, LOW), tonic=9, mode=mode, chords=chords)
    assert pitch_classes(named(cp.arrange_choir(song), "final_third")[0].clip.notes) == {third}


@pytest.mark.parametrize("style", cp.STYLES)
@pytest.mark.parametrize("heights", [(LOW,) * 4, WHOLE])
def test_voices_stay_in_their_ranges(style, heights):
    """Кроме «гитар»: рифф с перегрузом держит октаву и квинту к басу, тембр голоса там не слышен."""
    for voice in cp.arrange_choir(tune(*heights), style).voices:
        low, high = ch.BASS_RANGE if voice.group == "bass" else ch.BODIES[voice.clip.body]
        if not voice.group.startswith("amp") and "intro" not in voice.name:
            assert all(low <= note[0] <= high for note in voice.clip.notes), voice.name


def test_nothing_to_sing_and_unknown_style_are_said_out_loud():
    with pytest.raises(ValueError, match="нет мелодии"):
        cp.arrange_choir(replace(tune(LOW), melody=()))
    with pytest.raises(ValueError, match="стиля хора"):
        cp.arrange_choir(tune(LOW), "disco")


# ── задания движку ──────────────────────────────────────────────────────────────────────────────────────────────

def spec_of(clip: ch.Clip, bpm: float = 120.0) -> dict:
    return json.loads(chimera.clip_job(clip, bpm).spec)


def test_engine_gets_rests_no_overlaps_and_a_syllable_per_note():
    clip = ch.Clip("male", ((60, 1.0, 2.0, ch.NA), (62, 2.0, 1.0, ch.DUM), (64, 4.0, 1.0, ch.OOH)))
    spec = spec_of(clip)
    assert spec["notes"] == [[0, 1.0], [60, 1.0], [62, 1.0], [0, 1.0], [64, 1.0]]
    assert [syllable["text"] for syllable in spec["syllables"]] == ["na", "dum", "ooh"]
    assert spec["syllables"][1]["coda"] == [{"ipa": "m", "stress": 0}] and spec["syllables"][2]["onset"] == []
    assert (spec["bpm"], spec["t0"]) == (120.0, chimera.VOICE_LEAD_S)


@pytest.mark.parametrize("tint", [-0.6, 0.0, 0.6])
def test_another_singer_returns_to_pitch_and_tempo_after_stretching(tint):
    """Запись другого певца растягивают в ``2^(tint/12)`` раз: высота, темп и начало обязаны вернуться на место."""
    spec = spec_of(ch.Clip("female", ((64, 0.0, 1.0, ch.NA),), tint=tint))
    size = 2 ** (tint / 12)
    assert spec["notes"][0][0] - tint == pytest.approx(64, abs=1e-3)
    assert spec["bpm"] / size == pytest.approx(120, abs=1e-3)
    assert spec["t0"] * size == pytest.approx(chimera.VOICE_LEAD_S, abs=1e-3)


def test_engine_commands_name_their_own_files():
    plan = cp.arrange_choir(tune(LOW, LOW, LOW, LOW))
    jobs = chimera.plan_jobs(plan)
    assert set(jobs) == {job.key for job in jobs.values()}
    voice = next(job for job in jobs.values() if job.kind == "notes")
    beat = next(job for job in jobs.values() if job.kind == "beatbox")
    assert voice.command() == ("render", "notes", f"{voice.key}.json", voice.key, *voice.args, "--float")
    assert voice.wav == f"{voice.key}.wav"
    assert beat.command() == ("render", "beatbox", beat.key, *beat.args, "--float")
    assert beat.wav == f"{beat.key}/pattern.wav"


# ── затакт ──────────────────────────────────────────────────────────────────────────────────────────────────────

PICKUP = (PitchEvent(64, -1.0, 0.5, 1), PitchEvent(67, -0.5, 0.5, 1))


def up(song, *notes) -> ch.ChoirSong:
    """Та же песня с затактом ``(высота, доля)`` у мелодии и партий: ноты по половине доли перед первым тактом."""
    before = tuple((midi, at, 0.5) for midi, at in notes)
    return replace(song, melody=(*before, *song.melody), lines=tuple((*before, *line) for line in song.lines))


def solo_of(plan):
    """Что и когда поёт солист от начала записи: ``(доля, ступень)``."""
    return sorted((plan.lead_in + voice.at + note[1], int(note[0]) % 12) for voice in plan.voices
                  if voice.group == "lead" and not voice.name.startswith("final") for note in voice.clip.notes)


def test_every_voice_of_the_score_opens_with_its_own_pickup():
    low = mt.PartVoice("part:1", tuple(replace(event, midi=event.midi - 5) for event in score().melody))
    pickup = (mt.PartVoice("melody", PICKUP), mt.PartVoice("part:1", PICKUP[1:]))
    song = ch.song_of_score(score(voices=(low,), pickup=pickup))
    assert song.melody[:3] == ((64, -1.0, 0.5), (67, -0.5, 0.5), (69, 0.0, 1.0))
    assert song.lines[0][:2] == ((67, -0.5, 0.5), (64, 0.0, 1.0))
    assert song.bars == 1 and song.chords == ch.song_of_score(score(voices=(low,))).chords


@pytest.mark.parametrize("lines", [False, True])
def test_the_choir_starts_with_the_pickup_and_the_bars_stay_in_place(lines):
    """«Happy Birthday» начинается с «hap-py»: солист поёт затакт, а такты, битбокс и куски — где были."""
    plain = tune(*(LOW,) * 8, *(HIGH,) * 8)
    plain = replace(plain, lines=(plain.melody,)) if lines else plain
    before, plan = cp.arrange_choir(plain), cp.arrange_choir(up(plain, (62, -1.0), (64, -0.5)))
    assert (before.lead_in, plan.lead_in) == (0.0, 1.0)
    assert solo_of(plan)[:3] == [(0.0, 2), (0.5, 4), (1.0, 0)]
    assert [at - 1.0 for at, _tone in solo_of(plan)[2:]] == [at for at, _tone in solo_of(before)]
    assert (plan.beats, plan.beat_levels, plan.bars) == (before.beats, before.beat_levels, before.bars)
    assert plan.beats_total == before.beats_total + 1.0
    assert min(voice.at for voice in plan.voices) == -1.0
    assert all(note[1] >= 0 for voice in plan.voices for note in voice.clip.notes)


def test_passes_of_a_short_theme_are_joined_by_the_pickup():
    """Затакт следующего прохода поётся под конец предыдущего: последняя доля мелодии ему уступает."""
    plan = cp.arrange_choir(up(tune(LOW, LOW, LOW, LOW), (62, -1.0), (64, -0.5)))
    solo = [at for at, _tone in solo_of(plan)]
    assert plan.lead_in == 1.0 and solo[:3] == [0.0, 0.5, 1.0]
    turns = range(plan.bars // 4)
    joints = [[at - turn * 16.0 for at in solo if turn * 16.0 <= at < turn * 16.0 + 1.0] for turn in turns]
    assert [0.0, 0.5] in joints[1:] and all(joint in ([], [0.0, 0.5]) for joint in joints)
    assert all(voice.at % 16.0 == 15.0 for voice in plan.voices if not voice.name.startswith("final"))


def test_pickup_is_silent_when_the_solo_waits_for_the_intro():
    """После затакта солист молчит всё вступление — петь затакт незачем, и ждать его тоже."""
    song = up(tune(None, None, None, None, *(LOW,) * 8, *(HIGH,) * 4), (62, -1.0))
    plan = cp.arrange_choir(song)
    assert plan.lead_in == 0.0 and min(voice.at for voice in plan.voices) == 0.0
    late = up(tune(*(None,) * 12, *(LOW,) * 8, *(HIGH,) * 8), (62, -1.0))
    assert cp.late_start(late, cp.lead_of(late)) == 8
    assert cp.from_bar(late, 8).melody[0][1] == 16.0 and cp.from_bar(late, 0) is late


def test_second_voice_under_the_pickup_takes_the_first_chord():
    song = up(tune(LOW, LOW, LOW, LOW), (64, -1.0))
    assert cp.harmony(song, song.melody)[0][0] % 12 in song.chords[0][2]
