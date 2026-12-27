"""Classic-песня в модели v2: мелодия целиком по куплетам, аккомпанемент — выход ``harmonize`` (ADR-0149 §9 PR-11).

«Поставь Калинку»: хук — ВСЯ мелодия, куплет = один её проход, куплеты отличаются составом
(``knowledge.SONG_VERSES``: тема поверх пэда и баса → входят ударные → полный состав). Темп и тональность — из
мелодии (RTTTL), а не из club-окна. Ноты аккомпанемента здесь не сочиняются: бас, пэд и рисунки ударных — это
:class:`SongMaterial`, который собирает ``rob_box_mcp_tools.engine.classic`` из ``core.harmonize`` (библиотека с
10+ вшитыми фиксами, не переписывается; пакет без ROS её не импортирует). Здесь — только раскладка по форме,
тембры и уровни (``arrange.mix``).

Песня из материала партитуры (ADR-0154 PR-7B, :func:`score_song`): «сыграй <произведение>», когда произведение есть в
индексе партитур, — мелодия автора один раз, куплеты = секции материала (:func:`score_verses`), аккомпанемент — аккорды
автора арпеджио (фактура ``arp``, ``pad.arp_events``) и басовый голос автора, а не ``core/harmonize``.

Размер у песни свой (:mod:`.song_meter`, rob_box_project#3609): вальс звучит вальсом, в 4/4 его никто не переводит.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .. import knowledge as kn
from ..material import ChordSpan, Phrase, ScoreMaterial, ScoreSection, bar_beats, validate_material
from ..model import (
    BEATS_PER_BAR, STEPS_PER_BAR, Form, Grid, Harmony, HistoryKey, Hook, Key, Part, PitchEvent, Track, Transition,
    validate,
)
from ..instruments import asked_boost, shifted
from . import harmony, mix, pad, rhythm, song_meter
from .song_meter import Count, Span, Verse
from .song_start import lead_in, led_in, opening

#: Песня не стыкуется в DJ-сете; переход — только чтобы трек прошёл валидатор модели.
SONG_TRANSITION = Transition(8, 4, False)
SONG_ENERGY = 3
#: Стиль песни: бочка и уровни ролей (ADR-0153 §4.3: песенная форма стилей — второй шаг; пока стиль по умолчанию) с
#: уровнями песни поверх (``knowledge.SONG_ROLE_LEVEL_DB``: бас на высоте нот тише клубного, #3526).
SONG_STYLE = replace(kn.STYLES[kn.DEFAULT_STYLE],
                     role_level_db={**kn.STYLES[kn.DEFAULT_STYLE].role_level_db, **kn.SONG_ROLE_LEVEL_DB})
#: Ноты партии ``harmonize``: ``(midi | None, доли)``; у пэда вместо midi — кортеж аккорда.
Line = Sequence[Tuple[object, float]]


@dataclass(frozen=True)
class SongMaterial:
    """Мелодия и аккомпанемент одного прохода (куплета) — абсолютные MIDI и доли, как отдаёт ``harmonize``.

    ``drums``/``hats`` — рисунки на такт (16 шагов, ``knowledge.SONG_DRUM_SYMBOLS``), пустая строка — без них.
    ``pad_sus`` — длина удара аккорда пэда в долях; ``None`` — аккорд держится всю свою длительность.
    ``per_bar`` — долей в такте: 3 у песни на три четверти. Рисунков ударных у неё нет (они на 16 шагов): ударные и
    удары аккорда даёт размер (:mod:`.song_meter`).
    """

    melody_id: str
    title: str
    bpm: int
    root: int
    mode: str
    lead: Line
    bass: Line
    pad: Line
    pad_sus: Optional[float]
    drums: str
    hats: str
    per_bar: float = float(BEATS_PER_BAR)

    @property
    def beats(self) -> float:
        return float(sum(d for _n, d in self.lead))


def verse_count(theme_bars: int) -> int:
    """Проходов мелодии в песне: около ``SONG_TARGET_BARS`` тактов, не больше строк ``SONG_VERSES``."""
    most = max(kn.SONG_VERSES)
    return max(1, min(most, round(kn.SONG_TARGET_BARS / max(theme_bars, 1))))


def _line_spans(line: Line) -> List[Span]:
    """Созвучия партии ``harmonize`` за один проход: ``(доля, долей, ноты)``; паузы пропущены."""
    out: List[Span] = []
    beat = 0.0
    for notes, dur in line:
        tones = tuple(int(m) for m in (notes if isinstance(notes, tuple) else (notes,)) if m is not None)
        if tones:
            out.append((beat, float(dur), tones))
        beat += float(dur)
    return out


def _events(line: Line, offset: float, sus: Optional[float] = None) -> List[PitchEvent]:
    return [PitchEvent(m, offset + beat, min(float(sus), dur) if sus else dur, 2)
            for beat, dur, tones in _line_spans(line) for m in tones]


#: Сетка тональной партии песни: её ноты стоят на своих долях, а не на 16-х.
_FREE = rhythm.grid(())


def _part(role: str, synth: str, events: Sequence[PitchEvent], grid: Grid = _FREE) -> Optional[Part]:
    """Тональная партия из нот: регистр — от нижней до верхней; нот нет — и партии нет."""
    if not events:
        return None
    pitches = [e.midi for e in events]
    return Part(role, synth, grid, tuple(events), 0.0, (min(pitches), max(pitches)))


def _tonal(role: str, synth: str, line: Line, verses: Sequence[Verse], sus: Optional[float] = None) -> Optional[Part]:
    """Партия ``harmonize``: один проход с начала каждого куплета, где роль звучит."""
    return _part(role, synth, [e for verse in verses if role in verse.roles for e in _events(line, verse.start, sus)])


def _drum_part(role: str, grid: Grid) -> Part:
    """Партия ударной роли; бочка — сэмпл стиля с настоящим низом (``mix.kick_sound``)."""
    sample = mix.kick_sound(SONG_STYLE).sample if role == "kick" else 0
    return Part(role, kn.PLAY_SYNTH, grid, None, 0.0, (0, 0), sample)


def _drums(drums: str, hats: str) -> Dict[str, Part]:
    """Рисунки ``harmonize`` → сетки ролей (такт)."""
    steps: Dict[str, List[int]] = {}
    for pattern in (drums, hats):
        if pattern and len(pattern) != STEPS_PER_BAR:
            raise ValueError(f"рисунок ударных {pattern!r} не 16 шагов")
        for i, symbol in enumerate(pattern):
            role = kn.SONG_DRUM_SYMBOLS.get(symbol)
            if role is not None:
                steps.setdefault(role, []).append(i)
    return {role: _drum_part(role, rhythm.grid(on, accents={0: 3})) for role, on in steps.items()}


def _meter_drums(verses: Sequence[Verse], count: Count, form: Form) -> Dict[str, Part]:
    """Ударные такта не на 4/4 (:func:`.song_meter.drum_steps`): рисунок — на всю форму, такты модели его режут."""
    length = form.bars_total * STEPS_PER_BAR
    steps = song_meter.drum_steps(verses, count)
    return {role: _drum_part(role, rhythm.grid(on, length)) for role, on in steps.items()}


def _theme_count(material: SongMaterial) -> Count:
    """Счёт такта темы; партии разной длины или мелодия не в целое число тактов — ``ValueError``."""
    beats, per_bar = material.beats, int(material.per_bar)
    if per_bar < 1 or per_bar != material.per_bar:
        raise ValueError(f"такт {material.per_bar} долей: не целое число четвертей")
    for name, line in (("bass", material.bass), ("pad", material.pad)):
        if abs(sum(d for _n, d in line) - beats) > 1e-6:
            raise ValueError(f"{name}: длина {sum(d for _n, d in line)} долей ≠ мелодии {beats}")
    if beats % per_bar:
        raise ValueError(f"мелодия {beats} долей — не целое число тактов")
    return song_meter.count_of((per_bar, 4))


def _theme_verses(beats: float) -> List[Verse]:
    """Куплеты темы: каждый — вся мелодия (``knowledge.SONG_VERSES``)."""
    plan = kn.SONG_VERSES[verse_count(math.ceil(beats / BEATS_PER_BAR))]
    return [Verse(name, energy, roles, i * beats, (i + 1) * beats) for i, (name, energy, roles) in enumerate(plan)]


def _voiced_lead(part: Optional[Part], synth: Optional[str], shift: int) -> Optional[Part]:
    """Лид инструмента заказа (ADR-0157 §2.4): синт таблицы ``INSTRUMENTS`` и сдвиг октавы, если лид остаётся в
    коридоре песни (``instruments.shifted``); без инструмента — как был."""
    if part is None or not (synth or shift):
        return part
    pitches = [e.midi for e in part.pitches or ()]
    step = shifted(pitches, shift, kn.SONG_REGISTERS["lead"])
    return replace(part, synth_or_sample=synth or part.synth_or_sample,
                   pitches=tuple(replace(e, midi=e.midi + step) for e in part.pitches or ()),
                   register=(part.register[0] + step, part.register[1] + step))


def song_track(material: SongMaterial, *, seed: int, deck: str = "A", lead_synth: Optional[str] = None,
               lead_shift: int = 0) -> Track:
    """Трек-песня по материалу ``harmonize``; ``ValueError``/``TrackError`` — материал не ложится в модель.
    ``lead_synth``/``lead_shift`` — лид инструмента заказа (:func:`_voiced_lead`)."""
    count = _theme_count(material)
    verses = _theme_verses(material.beats)
    form = song_meter.verse_form(verses, count)
    synths = {role: random.Random(f"song:{seed}:{role}").choice(kn.SONG_TIMBRES[role]) for role in kn.TONAL_ROLES}
    drums = _drums(material.drums, material.hats)
    tonal = {"lead": _voiced_lead(_tonal("lead", synths["lead"], material.lead, verses), lead_synth, lead_shift),
             "bass": _tonal("bass", synths["bass"], material.bass, verses),
             "pad": _tonal("pad", synths["pad"], material.pad, verses, material.pad_sus)}
    if not count.square:
        drums = _meter_drums(verses, count, form)
        chords = [(verse.start + beat, dur, tones) for verse in verses
                  for beat, dur, tones in _line_spans(material.pad)]
        tonal["pad"] = _part("pad", synths["pad"], song_meter.accompany(chords, verses, count))
    # песня без «качания» и без клубного LPF-свипа: mix_parts по форме песни (PR-7)
    parts, track_mix = mix.mix_parts(SONG_STYLE, {**drums, **{r: p for r, p in tonal.items() if p is not None}}, form,
                                     lead_boost_db=asked_boost(lead_synth))
    form = replace(form, sections=tuple(replace(s, roles=frozenset(s.roles & set(parts))) for s in form.sections))
    key = Key(material.root, material.mode)
    hook = Hook(tuple(_events(material.lead, 0.0)), math.ceil(material.beats / BEATS_PER_BAR), material.melody_id)
    sha = hashlib.sha256(repr((material.melody_id, material.bpm, key, sorted(parts.items()))).encode()).hexdigest()[:8]
    track = Track(
        track_id=f"classic:{material.melody_id}:{deck}:{sha}", seed=seed, bpm=material.bpm, key=key, form=form,
        parts=parts, harmony=Harmony({}), hook=hook, mix=track_mix, energy=SONG_ENERGY,
        transition_in=SONG_TRANSITION, transition_out=SONG_TRANSITION,
        history_key=HistoryKey(kn.CLASSIC_HISTORY_KIT, "harmonize", material.melody_id, None, key.root),
    )
    validate(track)
    return track


# ── Песня из материала партитуры (ADR-0154 PR-7B) ──────────────────────────────────────────────────────────────

def _piece_bars(material: ScoreMaterial) -> int:
    end = max(e.beat + e.dur_beats for e in material.melody)
    return max(1, math.ceil(end / bar_beats(material.meter) - 1e-6))


def score_verses(material: ScoreMaterial) -> List[Tuple[str, int, int]]:
    """Куплеты песни ``(имя, первый такт, тактов)`` в тактах материала: секции партитуры по порядку (такты до первой
    — «intro»); без секций — фразы подряд, пока куплет не наберёт ``knowledge.SONG_SCORE_VERSE_BARS`` тактов (без
    фраз — по столько тактов). Покрывают пьесу от первого такта до последней ноты."""
    end = _piece_bars(material)
    marks = {s.bar: s.name for s in sorted(material.sections, key=lambda s: s.bar) if s.bar < end}
    if not marks:
        step = kn.SONG_SCORE_VERSE_BARS
        cuts = [p.bar for p in material.phrases if 0 < p.bar < end] or list(range(step, end, step))
        bounds = [0]
        for cut in cuts:
            if cut - bounds[-1] >= step:
                bounds.append(cut)
        marks = {b: "verse" for b in bounds}
    marks.setdefault(0, "intro")
    starts = sorted(marks)
    return [(marks[b], b, e - b) for b, e in zip(starts, starts[1:] + [end])]


def _notes(events: Sequence[PitchEvent]) -> List[PitchEvent]:
    """Ноты автора на его долях и полной длины: лига через тактовую черту держится."""
    return [PitchEvent(e.midi, e.beat, e.dur_beats, e.accent) for e in events]


def _octave_into(midi: int, register: Tuple[int, int]) -> int:
    while midi < register[0]:
        midi += 12
    while midi > register[1]:
        midi -= 12
    return midi


def _chord_spans(material: ScoreMaterial, register: Tuple[int, int]) -> List[Span]:
    """Аккорды автора → ``(доля, долей, обращение)`` на сетке 16-х: обращение — ближайшее к предыдущему
    (голосоведение), аккорд без тонов (``other``) — прима. Аккорд звучит до своего конца, сколько бы тактов ни занял."""
    out: List[Span] = []
    step = BEATS_PER_BAR / STEPS_PER_BAR
    for c in material.chords:
        start, beats = round(c.beat / step) * step, round(c.dur_beats / step) * step
        pcs = tuple((c.root_pc + i) % 12 for i in kn.CHORD_INTERVALS[c.quality])[:3]
        options = harmony.voicings(pcs, register)
        if beats <= 0 or not options:
            continue
        prev = out[-1][2] if out else None
        mid = sum(register) / 2

        def cost(v: Tuple[int, ...]) -> float:
            return sum(abs(a - b) for a, b in zip(v, prev)) if prev else abs(sum(v) / len(v) - mid)
        out.append((start, beats, min(options, key=lambda v: (cost(v), v))))
    return out


def _score_bass(material: ScoreMaterial, spans: Sequence[Span], register: Tuple[int, int]) -> List[PitchEvent]:
    """Басовый голос автора в регистре баса песни; голоса нет — прима аккорда автора на его длину."""
    if material.bass:
        return [replace(e, midi=_octave_into(e.midi, register)) for e in _notes(material.bass)]
    return [PitchEvent(_octave_into(min(v), register), b, d, 2) for b, d, v in spans]


def _sliced(events: Sequence[PitchEvent], verses: Sequence[Verse], role: str) -> List[PitchEvent]:
    """События роли в куплетах, где роль звучит; нота не переходит за конец песни."""
    end = verses[-1].end
    heard = [(verse.start, verse.end) for verse in verses if role in verse.roles]
    return [replace(e, dur_beats=min(e.dur_beats, end - e.beat)) for e in events
            if any(first <= e.beat < last for first, last in heard)]


def _wave(beats: Sequence[float]) -> List[int]:
    """Строка состава каждого куплета длиной ``beats`` долей: первый — тема над аккомпанементом, последний — полный
    состав, средние — волной (``knowledge.SONG_WAVE``), ступень — не короче ``knowledge.SONG_WAVE_BEATS``. Перед
    последним состав не полный: ему есть куда прибавить."""
    last = max(kn.SONG_VERSES) - 1
    out, step, held = [0], 0, 0.0
    for length in beats[1:-1]:
        if held >= kn.SONG_WAVE_BEATS:
            step, held = step + 1, 0.0
        held += length
        out.append(kn.SONG_WAVE[step % len(kn.SONG_WAVE)])
    return [*out[:-1], min(out[-1], last - 1), last]


def _score_plan(material: ScoreMaterial, count: Count, before: float) -> List[Verse]:
    """Куплеты материала в долях; состав — строки ``knowledge.SONG_VERSES``: один или два куплета — как у темы, больше —
    волной (:func:`_wave`). ``before`` — долей вступления: оно в первом куплете."""
    found = score_verses(material)
    rows = kn.SONG_VERSES[min(len(found), max(kn.SONG_VERSES))]
    beats = [bars * count.bar for _name, _bar, bars in found]
    picked = _wave(beats) if len(found) > len(rows) else range(len(found))
    out = []
    for i, ((name, bar, bars), row) in enumerate(zip(found, picked)):
        start = before + bar * count.bar if i else 0.0
        out.append(Verse(name, rows[row][1], rows[row][2], start, before + (bar + bars) * count.bar))
    return song_meter.fitting(out)


def from_bar(material: ScoreMaterial, bar: int) -> ScoreMaterial:
    """Материал с такта ``bar`` (такты исходного размера): ноты, аккорды, фразы и секции раньше него отброшены,
    остальное сдвинуто к началу — песня начинается с главного мотива. Аккорд, что начался раньше и ещё звучит, остаётся:
    без него аккомпанемент молчал бы до следующего."""
    if bar <= 0:
        return material
    shift = bar * bar_beats(material.meter)

    def heard(c: ChordSpan) -> ChordSpan:
        beat = max(0.0, c.beat - shift)
        return replace(c, beat=beat, dur_beats=c.beat + c.dur_beats - shift - beat)

    def notes(events):
        return tuple(replace(e, beat=e.beat - shift) for e in events if e.beat >= shift)
    return replace(material, melody=notes(material.melody), bass=notes(material.bass), pickup=(),
                   chords=tuple(heard(c) for c in material.chords if c.beat + c.dur_beats > shift + 1e-6),
                   phrases=tuple(Phrase(p.bar - bar, p.bars, p.relation, p.repeats)
                                 for p in material.phrases if p.bar >= bar),
                   sections=tuple(ScoreSection(s.name, s.bar - bar, s.bars, s.origin)
                                  for s in material.sections if s.bar >= bar))


def _score_accompaniment(spans: Sequence[Span], verses: Sequence[Verse], count: Count,
                         form: Form) -> Tuple[List[PitchEvent], Dict[str, Part]]:
    """Пэд и ударные песни из материала: такт в рисунок 4/4 — арпеджио 16-ми и ``knowledge.SONG_SCORE_DRUMS``, прочие
    размеры — удары своего такта (:mod:`.song_meter`)."""
    if count.square:
        return list(pad.arp_events(SONG_STYLE.arp_order, spans)), _drums(kn.SONG_SCORE_DRUMS, kn.SONG_SCORE_HATS)
    return song_meter.accompany(spans, verses, count), _meter_drums(verses, count, form)


def _score_bpm(material: ScoreMaterial) -> int:
    """Темп автора, без метронома — обычный для размера (``knowledge.SONG_METER_BPM``); в пределах тракта."""
    bpm = material.bpm or kn.SONG_METER_BPM.get(material.meter, kn.SONG_SCORE_BPM)
    return max(kn.BPM_RANGE[0], min(kn.BPM_RANGE[1], int(round(bpm))))


def score_song(material: ScoreMaterial, *, seed: int, deck: str = "A", references: Sequence[str] = (),
               lead_synth: Optional[str] = None, lead_shift: int = 0,
               match_min: float = kn.CLASSIC_REF_MATCH_MIN) -> Track:
    """Песня по материалу партитуры (ADR-0154 PR-7B): мелодия автора один раз (``knowledge.SONG_MAX_BARS``),
    куплеты — :func:`score_verses`, пэд — аккорды автора арпеджио (``pad.arp_events``, порядок ``Style.arp_order``
    стиля песни) или ударами такта (:mod:`.song_meter`), бас — голос автора; размер, темп и тональность — материала.
    Начинается песня с темы и её затакта (:mod:`.song_start`). Нет аккордов или трек не прошёл валидатор —
    ``ValueError``/``TrackError`` (вызывающий берёт RTTTL-песню).

    ``references`` — RTTTL того же произведения: узнаваемость — та же ``hook.theme_start``, что у DJ-трека (голос
    главного мотива становится мелодией, песня — с его первой ноты); мотива эталона в голосах нет — ``HookError``
    (тоже ``ValueError``): материал не годится. Порог узнаваемости — ``match_min`` (одиночная пьеса, ADR-0157 §8 В1)."""
    validate_material(material)
    count = song_meter.count_of(material.meter)
    key, bpm = material.key, _score_bpm(material)
    material, bar, upbeat = opening(material, references, match_min, bpm)
    before = lead_in(upbeat, count)
    material = from_bar(material, bar)
    verses = _score_plan(material, count, before)
    material = led_in(material, upbeat, before)
    spans = _chord_spans(material, kn.SONG_SCORE_PAD)
    if not spans:
        raise ValueError("у материала нет аккордов — аккомпанемент не из чего строить")
    form = song_meter.verse_form(verses, count)
    synths = {role: random.Random(f"song:{seed}:{role}").choice(kn.SONG_TIMBRES[role]) for role in kn.TONAL_ROLES}
    pad_events, drums = _score_accompaniment(spans, verses, count, form)
    lines = {"lead": _notes(material.melody), "pad": pad_events,
             "bass": _score_bass(material, spans, kn.SONG_REGISTERS["bass"])}
    grids = {"pad": rhythm.grid(range(STEPS_PER_BAR))} if count.square else {}
    found = {role: _part(role, synths[role], _sliced(events, verses, role), grids.get(role, _FREE))
             for role, events in lines.items()}
    found["lead"] = _voiced_lead(found["lead"], lead_synth, lead_shift)
    tonal = {role: part for role, part in found.items() if part is not None}
    parts, track_mix = mix.mix_parts(SONG_STYLE, {**drums, **tonal}, form, lead_boost_db=asked_boost(lead_synth))
    form = replace(form, sections=tuple(replace(s, roles=frozenset(s.roles & set(parts))) for s in form.sections))
    hook = Hook(tuple(tonal["lead"].pitches), form.bars_total, material.material_id)
    sha = hashlib.sha256(repr((material.material_id, bpm, key, sorted(parts.items()))).encode()).hexdigest()[:8]
    track = Track(
        track_id=f"classic:{material.material_id}:{deck}:{sha}", seed=seed, bpm=bpm, key=key, form=form,
        parts=parts, harmony=Harmony({}), hook=hook, mix=track_mix, energy=SONG_ENERGY,
        transition_in=SONG_TRANSITION, transition_out=SONG_TRANSITION,
        history_key=HistoryKey(kn.CLASSIC_HISTORY_KIT, "score", material.material_id, None, key.root),
    )
    validate(track)
    return track


__all__ = ["SONG_TRANSITION", "SongMaterial", "from_bar", "score_song", "score_verses", "song_track", "verse_count"]
