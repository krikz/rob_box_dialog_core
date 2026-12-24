"""Песня хора по форме (rob_box_project#5542): какой кусок за каким идёт, известно заранее, и у мелодии есть слова.

Партитуру режет на куски :mod:`choir_parts` — по высоте солиста и плотности нот. Здесь куски даны прямо (:class:`Part`):
вступление, припев, куплет; в куске — мелодия, аккорды и слог на каждую ноту. Слова поют солист и его дубли, бас и
подпевки идут по аккордам. Так поются песни, у которых есть слова, и новые, которые робот сочинил сам.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Mapping, Sequence, Tuple

from .choir import DOO, HEY, LA, OOH, ChoirPlan, ChoirSong, Note, Sound, SungNote, Voice, bass_notes, moved, pads
from .choir_parts import STYLES, ChoirStyle, Section, finished, loud_part, quiet_part, section_beats, sung_voice

Chord = Tuple[float, float, Tuple[int, ...]]  # (доля, длина, звуки 0..11: первым — основной тон)

#: Песня со словами: насколько солист громче обычного, а остальные тише, дБ. Без этого слова тонут в хоре:
#: распознаватель речи на полном миксе не слышал ни одного, с этим — слышит строчки целиком.
WORDS_DB: Mapping[str, float] = {"lead": 5.0, "voices": -3.0, "bass": -2.0}
WORDS_BEAT_DB = -4.0
#: Дубли, которые поют те же слова вместе с солистом, — ещё тише: их согласные смазывают его согласные.
WORDS_DOUBLES_DB = -3.5
#: Пока солист поёт, остальные тише ещё на столько дБ (низ — нет); в паузах между строчками — в полный голос.
WORDS_UNDER: Tuple[Tuple[str, float], ...] = (("kit", 12.0), ("hats", 14.0), ("voices", 8.0), ("bass", 12.0))


@dataclass(frozen=True)
class Part:
    """Кусок песни. Доли — от его начала, затакт — раньше нуля; ``words`` — слог на ноту, пусто — слоги стиля."""

    kind: str  # intro | quiet | build | loud
    bars: int
    chords: Tuple[Chord, ...]
    melody: Tuple[Note, ...] = ()
    words: Tuple[Sound, ...] = ()
    solo: str = "male"  # кто ведёт тихий кусок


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


def raised(part: Part, step: int) -> Part:
    """Тот же кусок на ``step`` полутонов выше: последний припев поднимают."""
    chords = tuple((at, beats, tuple((tone + step) % 12 for tone in tones)) for at, beats, tones in part.chords)
    return replace(part, melody=tuple(moved(part.melody, step)), chords=chords)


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
    words: Dict[float, Sound] = {}
    first = 0
    for part in form.parts:
        if part.words and len(part.words) != len(part.melody):
            raise ValueError(f"кусок {len(sections) + 1}: слогов {len(part.words)}, нот {len(part.melody)}")
        start = first * form.per_bar
        lead = [(midi, at + start, beats) for midi, at, beats in part.melody]
        words.update({round(note[1], 4): word for note, word in zip(lead, part.words)})
        chords += [(at + start, beats, tones) for at, beats, tones in part.chords]
        leads.append(lead)
        sections.append(Section(first, first + part.bars, part.kind, part.solo))
        first += part.bars
    entries = [lead[0][1] for lead in leads if lead] + [first * form.per_bar]
    trimmed = [[(midi, at, min([beats, *(entry - at for entry in entries if entry > at)])) for midi, at, beats in lead]
               for lead in leads]
    melody = tuple(sorted((note for lead in trimmed for note in lead), key=lambda note: note[1]))
    song = ChoirSong(form.bpm, form.per_bar, form.tonic, form.mode, melody, tuple(bass_line(chords, form.pulse)),
                     (), tuple(chords), pulse=form.pulse)
    return song, sections, trimmed, words


def _intro(song: ChoirSong, section: Section, low: Sequence[Note]) -> List[Voice]:
    """Вступление без солиста: бас и два голоса аккордом."""
    start, end = section.first * song.per_bar, section.last * song.per_bar
    out = [sung_voice(song, f"{section.tag}_bass", "male", [(*note, DOO) for note in low], ("bass", -4.0, 0.0, 0.05))]
    for body, near, side in (("female", 64, 0.5), ("male", 57, -0.5)):
        held = pads(song, start, end, body, OOH, near)
        out.append(sung_voice(song, f"{section.tag}_{body}", body, held, ("voices", -8.0, side, 0.25)))
    return out


def _with_words(style: ChoirStyle, words: Dict[float, Sound], last: Sound) -> ChoirStyle:
    """Тот же стиль, но солист и дубли поют слова; нота без слова — «ля»."""
    def solo(notes: Sequence[Note], _kind: str) -> List[SungNote]:
        return [(*note, words.get(round(note[1], 4), LA)) for note in notes]

    return replace(style, solo=solo, last=last)


def sing_form(form: Form, style: str = "band") -> ChoirPlan:
    """Песня по форме → партии хора."""
    song, sections, leads, words = _placed(form)
    chosen = _with_words(STYLES[style], words, form.last)
    voices: List[Voice] = []
    for section, sung in zip(sections, leads):
        start, end = section.first * song.per_bar, section.last * song.per_bar
        low = bass_notes([note for note in song.bass if start <= note[1] < end])
        if section.kind == "intro":
            voices += _intro(song, section, low)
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


__all__ = ["Chord", "Form", "Part", "bass_line", "raised", "sing_form"]
