"""Песня хора по форме (rob_box_project#5542): какой кусок за каким идёт, известно заранее, и у мелодии есть слова.

Партитуру режет на куски :mod:`choir_parts` — по высоте солиста и плотности нот. Здесь куски даны прямо (:class:`Part`):
вступление, припев, куплет; в куске — мелодия, аккорды и слог на каждую ноту. Слова поют солист и его дубли, бас и
подпевки идут по аккордам. Так поются песни, у которых есть слова, и новые, которые робот сочинил сам.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Dict, List, Mapping, Sequence, Tuple

from .choir import (
    DOO, HEY, LA, OOH, ChoirPlan, ChoirSong, Note, Sound, SungNote, Voice, bass_notes, moved, pads, scat_words, sung_by)
from .choir_parts import (
    STYLES, ChoirStyle, Section, finished, harmony, loud_part, other_lines, quiet_part, section_beats, sung_voice)

Chord = Tuple[float, float, Tuple[int, ...]]  # (доля, длина, звуки 0..11: первым — основной тон)

#: Песня со словами: насколько солист громче обычного, а остальные тише, дБ. Без этого слова тонут в хоре:
#: распознаватель речи на полном миксе не слышал ни одного, с этим — слышит строчки целиком.
WORDS_DB: Mapping[str, float] = {"lead": 5.0, "voices": -3.0, "bass": -2.0}
WORDS_BEAT_DB = -4.0
#: Дубли, которые поют те же слова вместе с солистом, — ещё тише: их согласные смазывают его согласные.
WORDS_DOUBLES_DB = -3.5
#: Пока солист поёт, остальные тише ещё на столько дБ (низ — нет); в паузах между строчками — в полный голос.
WORDS_UNDER: Tuple[Tuple[str, float], ...] = (("kit", 12.0), ("hats", 14.0), ("voices", 8.0), ("bass", 12.0))
#: Мелодия без слов: вступление — первый голос и второй под ним — и подголосок под словами, дБ.
INTRO_DB, TUNE_DB = (0.0, -3.0), -3.0

#: Порядок песни из одного, двух, … девяти кусков. ``raised`` — припев на тон выше, ``bridge`` — припев без слов.
ORDERS: Tuple[Tuple[str, ...], ...] = (
    ("chorus",),
    ("verse", "chorus"),
    ("verse", "second", "chorus"),
    ("verse", "chorus", "second", "raised"),
    ("verse", "chorus", "second", "chorus", "raised"),
    ("verse", "chorus", "second", "chorus", "bridge", "raised"),
    ("verse", "chorus", "second", "chorus", "bridge", "chorus", "raised"),
    ("verse", "chorus", "second", "chorus", "bridge", "verse", "chorus", "raised"),
    ("verse", "chorus", "second", "chorus", "bridge", "verse", "chorus", "second", "raised"),
)
#: Песня без названного срока и такты вступления, из которых выбирает срок.
USUAL, INTROS = ORDERS[3], (2, 4)
#: Куски вдвое короче: начало куплета и повтор конца припева. С ними песня подгоняется под любой срок.
HALVES = frozenset(("opening", "tag", "raised tag"))


@dataclass(frozen=True)
class Part:
    """Кусок песни. Доли — от его начала, затакт — раньше нуля; ``words`` — слог на ноту, пусто — слоги стиля."""

    kind: str  # intro | quiet | build | loud
    bars: int
    chords: Tuple[Chord, ...]
    melody: Tuple[Note, ...] = ()
    words: Tuple[Sound, ...] = ()
    solo: str = "male"  # кто ведёт тихий кусок
    bass: Tuple[Note, ...] = ()  # пусто — по аккордам
    tune: Tuple[Note, ...] = ()  # что поют подголоском под словами


@dataclass(frozen=True)
class Form:
    """Песня целиком: темп, размер, тональность последнего куска, куски по порядку и слог последнего аккорда."""

    bpm: float
    per_bar: float
    tonic: int
    mode: str
    parts: Tuple[Part, ...]
    pulse: float = 1.0
    last: Sound = HEY
    lyric: bool = False  # слова песни, а не слоги: солиста должно быть слышно


def _with_half(order: Tuple[str, ...]) -> Tuple[str, ...]:
    """Тот же порядок на полкуска длиннее: перед одним припевом — начало куплета, иначе в конце повтор припева."""
    if len(order) == 1:
        return ("opening", *order)
    return (*order, "raised tag" if order[-1] == "raised" else "tag")


def laid_out(seconds: float, tempo: Tuple[float, float], per_bar: float = 4.0,
             part_bars: int = 8) -> Tuple[Tuple[str, ...], int, float]:
    """Песня на ``seconds``: куски по порядку, тактов вступления и темп от ``tempo[0]`` до ``tempo[1]``.

    Срок закладывается в песню, а не отрезается от записи: ближе всего к нему, при равных — темп ближе к середине.
    """
    low, high = tempo

    def fitted(intro: int, order: Tuple[str, ...]) -> Tuple[float, float, Tuple[str, ...], int, float]:
        bars = intro + sum(part_bars // 2 if kind in HALVES else part_bars for kind in order) + 1
        beats = bars * per_bar
        bpm = round(min(max(beats * 60 / seconds, low), high), 1)
        return round(abs(beats * 60 / bpm - seconds), 1), abs(bpm - (low + high) / 2), order, intro, bpm

    orders = [*ORDERS, *map(_with_half, ORDERS)]
    return min(fitted(intro, order) for intro, order in product(INTROS, orders))[2:]


def raised(part: Part, step: int) -> Part:
    """Тот же кусок на ``step`` полутонов выше: последний припев поднимают."""
    chords = tuple((at, beats, tuple((tone + step) % 12 for tone in tones)) for at, beats, tones in part.chords)
    melody, bass, tune = (tuple(moved(notes, step)) for notes in (part.melody, part.bass, part.tune))
    return replace(part, chords=chords, melody=melody, bass=bass, tune=tune)


def bass_line(chords: Sequence[Chord], pulse: float) -> List[Note]:
    """Бас по аккордам: основной тон, со второй половины аккорда — квинта, перед сменой — снова основной, восьмой."""
    out: List[Note] = []
    for at, beats, tones in chords:
        root, fifth = 36 + tones[0], 36 + tones[min(2, len(tones) - 1)]
        half = beats / 2
        if beats < 2 * pulse:
            out.append((root, at, beats))
        elif beats < 4 * pulse:
            out += [(root, at, half), (fifth, at + half, half)]
        else:
            out += [(root, at, half - pulse / 2), (root, at + half - pulse / 2, pulse / 2),
                    (fifth, at + half, half - pulse / 2), (root, at + beats - pulse / 2, pulse / 2)]
    return out


def _placed(form: Form) -> Tuple[ChoirSong, List[Section], List[List[Note]], Dict[float, Sound]]:
    """Куски на своих тактах: песня целиком, границы, ноты солиста по кускам и слог на каждой доле мелодии."""
    sections: List[Section] = []
    leads: List[List[Note]] = []
    chords: List[Chord] = []
    bass: List[Note] = []
    tune: List[Note] = []
    words: Dict[float, Sound] = {}
    first = 0
    for part in form.parts:
        if part.words and len(part.words) != len(part.melody):
            raise ValueError(f"кусок {len(sections) + 1}: слогов {len(part.words)}, нот {len(part.melody)}")
        start = first * form.per_bar
        lead = _later(part.melody, start)
        words.update({round(note[1], 4): word for note, word in zip(lead, part.words)})
        chords += [(at + start, beats, tones) for at, beats, tones in part.chords]
        bass += _later(part.bass or bass_line(part.chords, form.pulse), start)
        tune += _later(part.tune, start)
        leads.append(lead)
        sections.append(Section(first, first + part.bars, part.kind, part.solo))
        first += part.bars
    entries = [lead[0][1] for lead in leads if lead] + [first * form.per_bar]
    trimmed = [[(midi, at, min([beats, *(entry - at for entry in entries if entry > at)])) for midi, at, beats in lead]
               for lead in leads]
    melody = tuple(sorted((note for lead in trimmed for note in lead), key=lambda note: note[1]))
    song = ChoirSong(form.bpm, form.per_bar, form.tonic % 12, form.mode, melody, tuple(bass),
                     (tuple(tune),) if tune else (), tuple(chords), pulse=form.pulse)
    return song, sections, trimmed, words


def _later(notes: Sequence[Note], start: float) -> List[Note]:
    return [(midi, at + start, beats) for midi, at, beats in notes]


def _intro(song: ChoirSong, section: Section, sung: Sequence[Note], low: Sequence[Note]) -> List[Voice]:
    """Вступление без солиста: бас и два голоса — мелодией куска, а нет её — аккордом."""
    start, end = section.first * song.per_bar, section.last * song.per_bar
    out = [sung_voice(song, f"{section.tag}_bass", "male", [(*note, DOO) for note in low], ("bass", -4.0, 0.0, 0.05))]
    if sung:
        theme = sung_by("female", sung)
        second = sung_by("male", harmony(song, theme))
        rows = [("female", scat_words(theme), INTRO_DB[0], 0.25), ("male", scat_words(second), INTRO_DB[1], -0.35)]
    else:
        rows = [(body, pads(song, start, end, body, OOH, near), -8.0, side)
                for body, near, side in (("female", 64, 0.5), ("male", 57, -0.5))]
    return out + [sung_voice(song, f"{section.tag}_{body}", body, notes, ("voices", level, side, 0.25))
                  for body, notes, level, side in rows]


def _hummed(song: ChoirSong, section: Section, sung: Sequence[Note]) -> List[Voice]:
    """Мелодия без слов под словами: по ней узнают песню, на которую они положены."""
    body, near = ("female", 0) if section.kind == "quiet" else ("child", 12)
    return [sung_voice(song, f"{section.tag}_tune", body, scat_words(sung_by(body, line, near)),
                       ("voices", TUNE_DB, 0.45, 0.2)) for line in other_lines(song, section, [sung])]


def _with_words(style: ChoirStyle, words: Dict[float, Sound], last: Sound) -> ChoirStyle:
    """Тот же стиль, но солист и дубли поют слова; нота без слова — «ля»."""
    def solo(notes: Sequence[Note], _kind: str) -> List[SungNote]:
        return [(*note, words.get(round(note[1], 4), LA)) for note in notes]

    return replace(style, solo=solo, last=last)


def sing_form(form: Form, style: str = "band") -> ChoirPlan:
    """Песня по форме → партии хора."""
    whole, sections, leads, words = _placed(form)
    song = replace(whole, lines=())
    chosen = _with_words(STYLES[style], words, form.last)
    voices: List[Voice] = []
    for section, sung in zip(sections, leads):
        start, end = section.first * song.per_bar, section.last * song.per_bar
        low = bass_notes([note for note in song.bass if start <= note[1] < end])
        voices += _hummed(whole, section, sung)
        if section.kind == "intro":
            voices += _intro(song, section, sung, low)
        elif section.kind == "loud":
            voices += loud_part(song, section, sung, low, chosen, near=0)
        else:
            voices += quiet_part(song, section, sung, low, chosen)
    beats, levels = section_beats(song, sections)
    plan = finished(song, sections[-1].last, voices, beats, levels, chosen)
    return _words_forward(plan) if form.lyric else plan


def _words_forward(plan: ChoirPlan) -> ChoirPlan:
    """Солист вперёд, хор и битбокс назад — чтобы разобрать слова. Последний аккорд — без слов, он в полный голос."""
    end = plan.bars * plan.song.per_bar
    voices = tuple(voice if voice.at >= end else replace(voice, level_db=voice.level_db + _words_db(voice))
                   for voice in plan.voices)
    levels = tuple((bar, kit, hats) if bar >= plan.bars else (bar, kit + WORDS_BEAT_DB, hats + WORDS_BEAT_DB)
                   for bar, kit, hats in plan.beat_levels)
    return replace(plan, voices=voices, beat_levels=levels, under_lead=WORDS_UNDER)


def _words_db(voice: Voice) -> float:
    doubles = voice.group == "voices" and any(sound.raw for *_note, sound in voice.clip.notes)
    return WORDS_DB.get(voice.group, 0.0) + (WORDS_DOUBLES_DB if doubles else 0.0)


__all__ = ["Chord", "Form", "HALVES", "ORDERS", "Part", "USUAL", "bass_line", "laid_out", "raised", "sing_form"]
