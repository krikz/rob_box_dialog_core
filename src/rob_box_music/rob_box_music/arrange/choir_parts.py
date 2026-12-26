"""Раскладка песни на хор (rob_box_project#5542): кто, что и когда поёт и где отбивает битбокс.

:func:`arrange_choir` берёт :class:`ChoirSong` и решает сам: короткая тема поётся проходами, длинная партитура —
кусками по два такта. Стиль (:func:`choir_style`): ``band`` — группа с битбоксом, ``guitars`` — ещё и «гитары» через
перегруз, ``hall`` — зал без битбокса. Чем стили отличаются, записано в :data:`STYLES`; партии по стилю не ветвятся.
"""

from __future__ import annotations

import statistics
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .. import knowledge as kn
from .choir import (AAH, BODIES, DOO, HEY, LA, OOH, THEME_PASSES, THEME_SECONDS, THEME_TARGET_SECONDS, ChoirPlan,
                    ChoirSong, Clip, Note, Sound, SungNote, Voice, bass_notes, bass_words, clip_of, folded, moved,
                    octave_for, pads, riff_words, scat_words, solo_words, sung_by, within)
from .choir_beat import beat_bar, has_beat
from .choir_lines import whole_end, whole_start, worded_bar

#: Песня не длиннее LONGEST секунд поётся целиком; из длинной — SCORE, если припева не слышно, а с припевом — от
#: SHORTEST до LONGEST, припева — CHORUS.
SCORE_SECONDS, SHORTEST_SECONDS, LONGEST_SECONDS, CHORUS_SECONDS = 45.0, 25.0, 75.0, 24.0
#: Такт короче — кусок из двух тактов пролетает за пару секунд, и солисты сменяют друг друга на полуслове.
SHORT_BAR_SECONDS = 1.25
#: Громкость куска (:func:`_energies`), с которой он громкий.
LOUD_ENERGY = 0.62
#: Медленнее — битбокс только мешает.
HALL_BPM = 66.0
#: Солист вступает позже ``LATE_ENTRY`` секунд — от вступления остаётся 8, 4, 2 такта или один, не длиннее ``INTRO``.
LATE_ENTRY_SECONDS, INTRO_SECONDS = 12.0, 10.0
#: Солист молчит дольше стольких долей — поёт мелодия.
HOLE_BEATS = 16.0
#: Нота на столько полутонов ниже середины соседей (стольких долей в обе стороны) — уже не мелодия.
DIP, DIP_BEATS = 15, 8.0
#: Песня со словами: насколько солист громче обычного, а остальные тише, дБ. Без этого слова тонут в хоре:
#: распознаватель речи на полном миксе не слышал ни одного, с этим — слышит строчки целиком.
WORDS_DB: Mapping[str, float] = {"lead": 5.0, "voices": -3.0, "bass": -2.0, "amp": -5.0, "amp_left": -5.0,
                                 "amp_right": -5.0}
WORDS_BEAT_DB = -4.0
#: Дубли, которые поют те же слова вместе с солистом, — ещё тише: их согласные смазывают его согласные.
WORDS_DOUBLES_DB = -3.5
#: Пока солист поёт, остальные тише ещё на столько дБ (низ — нет); в паузах между строчками — в полный голос.
#: «Гитары» — это и перегруз (``amp``), и сам голос под ним (``guitar_voice``).
WORDS_UNDER: Tuple[Tuple[str, float], ...] = (("kit", 12.0), ("hats", 14.0), ("voices", 8.0), ("bass", 12.0),
                                              ("amp", 14.0), ("guitar_voice", 14.0))


def choir_style(genres: str, bpm: float) -> str:
    """Стиль хора по жанрам библиотеки («rock-pop») и темпу."""
    if bpm and bpm < HALL_BPM:
        return "hall"
    words = genres.lower().replace(",", " ").replace("-", " ").split()
    return next((kn.CHOIR_GENRES[word] for word in words if word in kn.CHOIR_GENRES), "band")


# ── Чем стили отличаются ────────────────────────────────────────────────────────────────────────────────────────

#: «Гитары» — рифф баса голосами через перегруз: имя, тело, полутонов над басом, канал, дБ.
_Guitar = Tuple[str, str, int, str, float]
_GUITARS: Tuple[_Guitar, ...] = (("low", "male", 0, "amp", 0.0), ("fifth", "male", 7, "amp_left", 0.0),
                                 ("octave", "female", 12, "amp_right", -1.0))
#: Подпевки громкого куска: панорама, тело, нота, от которой ищутся ближайшие звуки аккорда.
_CHORUS = ((-0.6, "female", 65), (0.6, "male", 57))
#: Нота последнего аккорда: имя, тело, миди, группа, дБ, панорама.
_LastNote = Tuple[str, str, int, str, float, float]


def _la_words(notes: Sequence[Note], _kind: str = "") -> List[SungNote]:
    return [(*note, LA) for note in notes]


def _guitar_chord(_song: ChoirSong, low: int) -> List[_LastNote]:
    return [(f"amp_{name}", body, low + step, group, -3.0 + extra, 0.0) for name, body, step, group, extra in _GUITARS]


def _choir_chord(song: ChoirSong, low: int) -> List[_LastNote]:
    """Квинта под мужской голос и терция — по ладу песни — под женский."""
    return [("fifth", "male", low + 7 if low < 48 else low - 5, "voices", -4.0, -0.45),
            ("third", "female", _pitches(_home(song)[1], 60, 79)[0], "voices", -6.0, -0.2)]


@dataclass(frozen=True)
class ChoirStyle:
    """Стиль хора: слоги, последний аккорд, подпевки, «гитары» и битбокс."""

    theme: Callable[[Sequence[Note]], List[SungNote]]  # слоги темы
    solo: Callable[[Sequence[Note], str], List[SungNote]]  # слоги солиста партитуры: ноты и вид куска
    last: Sound  # слог последнего аккорда
    chord: Callable[[ChoirSong, int], List[_LastNote]]  # что в последнем аккорде кроме примы; второе — нота баса
    chorus: Tuple[Tuple[float, str, int], ...]
    guitars: Tuple[_Guitar, ...] = ()
    beatbox: bool = True


STYLES: Mapping[str, ChoirStyle] = {
    "band": ChoirStyle(scat_words, solo_words, HEY, _choir_chord, _CHORUS),
    "guitars": ChoirStyle(scat_words, solo_words, HEY, _guitar_chord, (), _GUITARS),
    "hall": ChoirStyle(_la_words, _la_words, LA, _choir_chord, _CHORUS, beatbox=False),
}


# ── Тема проходами ──────────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class _Place:
    clip: str
    group: str
    level_db: float
    pan: float = 0.0
    wet: float = 0.15


#: Проход → партии: солист и бас; женский голос с подпевками; без солиста; все вместе.
_PASS_VOICES: Mapping[str, Tuple[_Place, ...]] = {
    "quiet": (_Place("bass", "bass", -6), _Place("man", "lead", -3), _Place("late", "voices", -15, -0.45, 0.25)),
    "full": (_Place("bass", "bass", -3), _Place("woman", "lead", 1), _Place("man", "voices", -5, -0.45, 0.2),
             _Place("under", "voices", -6, 0.45, 0.2), _Place("hum_women", "voices", -13, -0.6, 0.3),
             _Place("hum_men", "voices", -13, 0.6, 0.3)),
    "break": (_Place("bass", "bass", -1), _Place("hum_women", "voices", -9, -0.6, 0.3),
              _Place("hum_men", "voices", -9, 0.6, 0.3)),
    "loud": (_Place("bass", "bass", 0), _Place("woman", "lead", 2), _Place("man", "voices", -2, -0.45, 0.2),
             _Place("under", "voices", -4, 0.45, 0.2), _Place("child", "voices", -6, 0.2, 0.2),
             _Place("open_women", "voices", -11, -0.6, 0.3), _Place("open_men", "voices", -11, 0.6, 0.3)),
}
#: Проход → рисунок, последний такт, тарелочки, дБ бочки с малым, дБ тарелочек.
_PASS_BEATS: Mapping[str, Tuple[str, str, str, float, float]] = {
    "quiet": ("quiet", "last", "ticks", -9, -16), "full": ("build", "last", "ticks", -5, -12),
    "break": ("groove", "fill", "open", -1, -9), "loud": ("groove", "fill", "open", 0, -7),
}


def harmony(song: ChoirSong, notes: Sequence[Note]) -> List[Note]:
    """Второй голос под солистом: ближайший снизу звук аккорда, не ближе малой терции."""
    out: List[Note] = []
    for midi, at, beats in notes:
        tones = _tones(song, at)
        out.append((max(spot for spot in range(int(midi) - 9, int(midi) - 2) if spot % 12 in tones), at, beats))
    return out


def _tones(song: ChoirSong, at: float) -> Tuple[int, ...]:
    """Аккорд, который звучит на доле ``at``; аккордов нет — тоника."""
    return next((tones for start, _beats, tones in reversed(song.chords) if start <= at), _home(song))


def _home(song: ChoirSong) -> Tuple[int, ...]:
    """Тоническое трезвучие, каким оно звучит в песне; в песне его нет — по ладу."""
    tonic = song.tonic % 12
    third = 3 if song.mode not in ("major", "mixolydian", "lydian") else 4
    by_mode = (tonic, (tonic + third) % 12, (tonic + 7) % 12)
    return next((tones for _at, _beats, tones in reversed(song.chords) if tones[0] == tonic), by_mode)


def _pitches(tone: int, low: int, high: int) -> List[int]:
    """Все высоты ступени ``tone`` от ``low`` до ``high``."""
    return [midi for midi in range(low, high + 1) if midi % 12 == tone % 12]


def _pass_melody(song: ChoirSong) -> Tuple[List[Note], float]:
    """Мелодия одного прохода темы и доля, с которой она звучит. С затактом проходы сцеплены: под конец прохода уже
    поётся затакт следующего."""
    notes = song.lead or song.melody
    start = pickup(song, notes, 0)
    end = song.bars * song.per_bar + start
    return [(midi, at, min(beats, end - at)) for midi, at, beats in notes if at < end - 1e-6], start


def _theme_clips(song: ChoirSong, melody: Sequence[Note], start: float,
                 words: Callable[[Sequence[Note]], List[SungNote]]) -> Dict[str, Clip]:
    size = song.bars * song.per_bar
    middle = (song.bars + 1) // 2 * song.per_bar
    step = octave_for(melody, "female")
    woman = sung_by("female", melody)
    man = sung_by("male", melody, near=step - 12)
    child = sung_by("child", melody, near=step + 12)
    under = folded(harmony(song, woman), *BODIES["female"])
    clips = {
        "man": clip_of("male", words(man), start), "woman": clip_of("female", words(woman), start, vibrato=18.0),
        "child": clip_of("child", words(child), start),
        "under": clip_of("female", words(under), start, tint=-0.6),
        "bass": clip_of("male", bass_words(bass_notes(song.bass)), start, vibrato=0.0),
        "late": clip_of("female", pads(song, middle, size, "female", OOH, 62), start, tint=-0.5),
    }
    solo = [(*note, OOH) for note in woman]
    for name, sound in (("hum", OOH), ("open", AAH)):
        for side, body, near, tint in (("women", "female", 65, -0.6), ("men", "male", 57, 0.6)):
            clips[f"{name}_{side}"] = clip_of(body, pads(song, 0, size, body, sound, near, solo), start, tint=tint)
    return clips


def _theme_plan(song: ChoirSong, style: ChoirStyle) -> ChoirPlan:
    count = min(max(round(THEME_TARGET_SECONDS / song.seconds(song.bars)), min(THEME_PASSES)), max(THEME_PASSES))
    kinds = THEME_PASSES[count]
    melody, start = _pass_melody(song)
    verses = [_theme_clips(song, melody, start, with_words(style.theme, verse)) for verse in song.words or ((),)]
    voices, beats, levels = [], [], []
    for turn, kind in enumerate(kinds):
        first = turn * song.bars
        clips = verses[(turn - kinds[:turn].count("break")) % len(verses)]  # в проигрыше куплет не сменился
        voices += [Voice(f"{kind}{first}_{place.clip}", clips[place.clip], first * song.per_bar + start,
                         place.group, place.level_db, place.pan, place.wet) for place in _PASS_VOICES[kind]]
        kit, last, hats, kit_db, hats_db = _PASS_BEATS[kind]
        levels.append((first, kit_db, hats_db))
        for turn_bar in range(song.bars):
            closing = turn_bar == song.bars - 1
            loud = hats == "open" and turn_bar % 4 == 0
            beats += beat_bar(song, first + turn_bar, last if closing else kit, "crash" if loud else hats, turn_bar)
    return finished(song, count * song.bars, voices, beats, levels, style)


# ── Партитура кусками ───────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Section:
    first: int  # такт
    last: int
    kind: str  # intro | riff | quiet | build | loud
    solo: str = "male"  # кто ведёт тихий кусок; громкий ведёт женский голос

    @property
    def tag(self) -> str:
        return f"{self.kind}{self.first}"


#: Кусок → дБ бочки с малым, дБ тарелочек.
_SECTION_DB = {"intro": (-10, -30), "riff": (-1, -8), "quiet": (-9, -16), "build": (-6, -13), "loud": (0, -7)}


def cut_at(song: ChoirSong, lead: Sequence[Note], seconds: float) -> int:
    """Сколько тактов петь: песня не длиннее :data:`LONGEST_SECONDS` — целиком; из длинной — до конца первого припева,
    а нет его — до границы фразы от :data:`SHORTEST_SECONDS` до ``seconds``.

    Припев — громкий кусок (:func:`_energies`) от двух окон, который кончается не раньше :data:`SHORTEST_SECONDS`.
    """
    if song.seconds(song.bars) <= LONGEST_SECONDS:
        return song.bars
    longest = max(1, int(seconds / song.seconds(1)))
    first = min(8, longest)
    for start, end in loud_runs(song, lead):
        if song.seconds(end) >= SHORTEST_SECONDS and song.seconds(start) <= LONGEST_SECONDS - CHORUS_SECONDS:
            longest = min(end, max(longest, int(start + CHORUS_SECONDS / song.seconds(1))))
            first = start + _unit(song)
            break
    if song.bars <= longest:
        return song.bars
    borders = [bar for bar, _bars, _repeats in song.phrases
               if first <= bar <= longest and song.seconds(bar) >= SHORTEST_SECONDS]
    return max(borders, default=max(2, longest // 2 * 2))


def loud_runs(song: ChoirSong, lead: Sequence[Note]) -> List[Tuple[int, int]]:
    """Громкие места всей песни длиной от двух окон: (с какого такта, по какой)."""
    windows = _windows(song, song.bars)
    runs: List[Tuple[int, int]] = []
    for (first, last), energy in zip(windows, _energies(song, lead, windows)):
        if energy is None or energy < LOUD_ENERGY:
            continue
        if runs and runs[-1][1] == first:
            runs[-1] = (runs[-1][0], last)
        else:
            runs.append((first, last))
    return [run for run in runs if run[1] - run[0] >= 2 * _unit(song)]


def lead_of(song: ChoirSong) -> List[Note]:
    """Что поёт солист: партия ``song.lead``, а нет её — мелодия песни без провалов вниз."""
    clean = _without_dips(song.melody)
    return _without_holes(song.lead, clean) if song.lead else clean


def _without_dips(melody: Sequence[Note]) -> List[Note]:
    """Мелодия без нот, которые намного (:data:`DIP`) ниже и её самой, и соседних: это аккомпанемент слышен в её
    паузе. Низкое место песни остаётся: там внизу и соседи."""
    starts = [at for _midi, at, _beats in melody]

    def middle(notes: Sequence[Note]) -> float:
        return statistics.median(midi for midi, _at, _beats in notes)

    def low(at: float) -> float:
        near = melody[bisect_left(starts, at - DIP_BEATS):bisect_right(starts, at + DIP_BEATS)]
        return min(usual, middle(near)) - DIP

    usual = middle(melody)
    return [note for note in melody if note[0] > low(note[1])]


def _without_holes(lead: Sequence[Note], melody: Sequence[Note]) -> List[Note]:
    """Солист, вступив, молчит дольше :data:`HOLE_BEATS` — в проигрыше поёт мелодия партитуры."""
    ends = [at + beats for _midi, at, beats in lead]
    starts = [at for _midi, at, _beats in lead[1:]] + [melody[-1][1] + melody[-1][2]]
    holes = [(end, start) for end, start in zip(ends, starts) if start - end >= HOLE_BEATS]
    extra = [note for note in melody if any(end <= note[1] and note[1] + note[2] <= start for end, start in holes)]
    return sorted((*lead, *extra), key=lambda note: note[1])


def late_start(song: ChoirSong, lead: Sequence[Note]) -> int:
    """С какого такта петь: солист вступает позже :data:`LATE_ENTRY_SECONDS` — вступление режется. Из длинной песни
    поётся кусок, и отсчёт — от темы: без неё песню не узнать. Тема под самый конец — песня с начала; слов в куске
    почти нет — от строки, где они есть (:func:`.choir_lines.worded_bar`)."""
    entry = int(next((at for _midi, at, _beats in lead if at >= 0), 0.0) // song.per_bar)
    if song.seconds(song.bars) > LONGEST_SECONDS:
        if song.seconds(song.bars - song.theme_bar) >= SHORTEST_SECONDS:
            entry = max(entry, song.theme_bar)
        entry = worded_bar(song, entry, SCORE_SECONDS)
    if song.seconds(entry) <= LATE_ENTRY_SECONDS:
        return 0
    return entry - next((bars for bars in (8, 4, 2) if song.seconds(bars) <= INTRO_SECONDS), 1)


def from_bar(song: ChoirSong, first: int) -> ChoirSong:
    """Песня без первых ``first`` тактов."""
    if not first:
        return song
    start = first * song.per_bar

    def later(rows: Sequence[tuple], place: int = 1) -> tuple:
        """Что начинается с доли ``start`` и дальше, счёт — от неё; доля в строке — на месте ``place``."""
        return tuple((*row[:place], row[place] - start, *row[place + 1:]) for row in rows if row[place] >= start)

    return replace(song, melody=later(song.melody), bass=later(song.bass), lead=later(song.lead),
                   lines=tuple(line for line in map(later, song.lines) if line),
                   chords=later(song.chords, 0),
                   phrases=tuple((bar - first, *rest) for bar, *rest in song.phrases if bar >= first),
                   theme_bar=max(0, song.theme_bar - first), lyrics=tuple(later(verse, 0) for verse in song.lyrics),
                   words=tuple(later(verse, 0) for verse in song.words))


def _unit(song: ChoirSong) -> int:
    """Тактов в окне, по которому меряется громкость куска: два, а коротких (2/4, быстрый вальс) — четыре."""
    return 2 if song.per_bar >= 3 and song.seconds(1) >= SHORT_BAR_SECONDS else 4


def _windows(song: ChoirSong, bars: int) -> List[Tuple[int, int]]:
    unit = _unit(song)
    return [(bar, min(bars, bar + unit)) for bar in range(0, bars, unit)]


def _bars_of(song: ChoirSong, notes: Sequence[Note], first: int, last: int) -> List[Note]:
    return within(notes, first * song.per_bar, last * song.per_bar)


def _sings(song: ChoirSong, notes: Sequence[Note], first: int, last: int) -> bool:
    """В тактах ``[first, last)`` солист поёт, а не берёт затакт: три ноты или долгие ноты на две пятых времени."""
    return len(notes) >= 3 or sum(beats for _m, _at, beats in notes) >= 0.4 * (last - first) * song.per_bar


def _heights(song: ChoirSong, lead: Sequence[Note], windows: Sequence[Tuple[int, int]]) -> List[Optional[float]]:
    """Окно → средняя высота солиста; None — он в нём не поёт."""
    parts = [(window, _bars_of(song, lead, *window)) for window in windows]
    return [statistics.mean(note[0] for note in notes) if _sings(song, notes, *window) else None
            for window, notes in parts]


def _energies(song: ChoirSong, lead: Sequence[Note], windows: Sequence[Tuple[int, int]]) -> List[Optional[float]]:
    """Окно → громкость 0..1 по высоте солиста, плотности нот и повторам фразы; None — солист ещё не вступил."""
    means = _heights(song, lead, windows)
    known = [mean for mean in means if mean is not None]
    if not known:
        return [0.5] * len(windows)
    low, spread = min(known), max(4.0, max(known) - min(known))
    everything = [note for line in (*song.lines, song.bass, song.melody) for note in line]
    counts = [len(_bars_of(song, everything, *window)) for window in windows]
    repeats = {bar + n: count for bar, size, count in song.phrases for n in range(size)}
    entered = next(index for index, mean in enumerate(means) if mean is not None)
    out: List[Optional[float]] = []
    for index, (first, _last) in enumerate(windows):
        height = means[index] if means[index] is not None else low + spread / 3
        energy = 0.6 * (height - low) / spread + 0.25 * counts[index] / max(1, *counts)
        out.append(None if index < entered else energy + 0.15 * (repeats.get(first, 1) > 1))
    return out


def sections_of(song: ChoirSong, lead: Sequence[Note], bars: int) -> List[Section]:
    """Куски: вступление (солиста ещё нет), тихие, разгон перед громким, громкие."""
    windows = _windows(song, bars)
    marks = ["intro" if energy is None else "loud" if energy >= LOUD_ENERGY else "quiet"
             for energy in _energies(song, lead, windows)]
    out: List[Section] = []
    for (first, last), kind in zip(windows, _shaped(marks)):
        if out and out[-1].kind == kind:
            out[-1] = Section(out[-1].first, last, kind)
        else:
            out.append(Section(first, last, kind))
    return out


def _shaped(marks: Sequence[str]) -> List[str]:
    """Песня кончается всем хором: последняя треть тихого хвоста — громкая; два окна перед громким — разгон."""
    out = list(marks)
    entered = next((index for index, mark in enumerate(out) if mark != "intro"), len(out))
    calm = max((index + 1 for index, mark in enumerate(out) if mark == "loud"), default=entered)
    tail = calm + (len(out) - calm) * 2 // 3
    out[tail:] = ["loud"] * (len(out) - tail)
    for index in range(len(out) - 1, 0, -1):
        if out[index] == "loud" and out[index - 1] == "quiet":
            for back in (index - 1, index - 2):
                if back > entered and out[back] == "quiet":
                    out[back] = "build"
    return out


def common_share(notes: Sequence[Note], others: Sequence[Note]) -> float:
    """Доля нот, которые другой голос берёт в то же время на той же ступени (октава не важна)."""
    heard = {(at, midi % 12) for midi, at, _beats in others}
    return sum((at, midi % 12) in heard for midi, at, _beats in notes) / max(1, len(notes))


def _riff_bars(song: ChoirSong, head: Section) -> int:
    """Сколько тактов вступления партии играют в ритме баса — это рифф."""
    onsets = {at for _midi, at, _beats in song.bass}
    riffs = 0
    for bar in range(head.first, head.last, 2):
        lines = [_bars_of(song, line, bar, bar + 2) for line in song.lines]
        lines = [notes for notes in lines if notes and common_share(notes, song.bass) < 0.5]
        together = [sum(at in onsets for _m, at, _b in notes) / len(notes) for notes in lines if len(notes) >= 6]
        if not together or max(together) < 0.6:
            break
        riffs += 2
    return min(riffs, head.last - head.first)


def split_intro(song: ChoirSong, sections: List[Section]) -> List[Section]:
    """Вступление с «гитарами»: рифф — первая половина чисто, вторая с перегрузом; остальное — тихий кусок."""
    if sections[0].kind != "intro":
        return sections
    head = sections[0]
    riffs = _riff_bars(song, head)
    clean = riffs // 4 * 2 or riffs
    borders = [(head.first, head.first + clean, "intro"), (head.first + clean, head.first + riffs, "riff"),
               (head.first + riffs, head.last, "quiet")]
    out = [Section(*border) for border in borders if border[1] > border[0]]
    if out[-1].kind == "quiet" and len(sections) > 1 and sections[1].kind == "quiet":
        return out[:-1] + [Section(out[-1].first, sections[1].last, "quiet")] + sections[2:]
    return out + sections[1:]


def pickup(song: ChoirSong, lead: Sequence[Note], bar: int) -> float:
    """Доля, с которой солист начинает кусок: затакт — ноты после вдоха прямо перед тактовой чертой, а у первого такта
    песни — всё, что до него."""
    if not bar:
        return min(0.0, lead[0][1]) if lead else 0.0
    start = bar * song.per_bar
    for _midi, at, _beats in lead:
        if not start - song.per_bar / 2 <= at < start:
            continue
        previous = max((begin + beats for _m, begin, beats in lead if begin < at), default=0.0)
        if at - previous >= 0.4:
            return at
    return start


def _lead_part(song: ChoirSong, lead: Sequence[Note], sections: Sequence[Section], index: int) -> List[Note]:
    """Ноты солиста в куске: от своего затакта до затакта следующего куска."""
    first = pickup(song, lead, sections[index].first)
    last = sections[index].last * song.per_bar
    if index + 1 < len(sections):
        last = pickup(song, lead, sections[index + 1].first)
    return within(lead, first, last)


def sung_voice(song: ChoirSong, name: str, body: str, notes: Sequence[SungNote], place: Tuple[str, float, float, float],
           vibrato: float = 14.0, tint: float = 0.0) -> Voice:
    """Партия куска: запись начинается с такта первой ноты, а затакт песни — с неё самой. ``place`` — группа, дБ,
    панорама, комната."""
    first = min((note[1] for note in notes), default=0.0)
    origin = first if first < 0 else first // song.per_bar * song.per_bar
    return Voice(name, clip_of(body, notes, origin, vibrato=vibrato, tint=tint), origin, *place)


def other_lines(song: ChoirSong, section: Section, taken: Sequence[Sequence[Note]]) -> List[List[Note]]:
    """Подголоски: что в партитуре звучит помимо солиста и баса — до двух голосов сразу. Смотрим по окнам: голос,
    который в куплете повторяет солиста, во вступлении может играть своё."""
    slots: List[List[Note]] = [[], []]
    unit = _unit(song)
    for bar in range(section.first, section.last, unit):
        fresh: List[List[Note]] = []
        for line in song.lines:
            notes = _bars_of(song, line, bar, min(bar + unit, section.last))
            if notes and all(common_share(notes, other) < 0.7 for other in (*taken, *fresh)):
                fresh.append(notes)
        for slot, notes in zip(slots, fresh):
            slot += notes
    return [slot for slot in slots if len(slot) >= 3]


def _pad(song: ChoirSong, name: str, body: str, section: Section, start: float, solo: Sequence[Note],
         place: Tuple[str, float, float, float], tint: float) -> Voice:
    sound = AAH if section.kind == "loud" else OOH
    held = pads(song, section.first * song.per_bar, section.last * song.per_bar, body, sound, start,
                [(*note, OOH) for note in solo])
    return sung_voice(song, f"{section.tag}_{name}", body, held, place, tint=tint)


def _amplified(song: ChoirSong, section: Section, low: Sequence[Note], guitars: Sequence[_Guitar]) -> List[Voice]:
    """«Гитары»: рифф баса квинтаккордом в две октавы, всё — через перегруз."""
    return [sung_voice(song, f"{section.tag}_amp_{name}", body, riff_words(moved(low, step)),
                   (group, -3.0 + extra, 0.0, 0.1), vibrato=0.0)
            for name, body, step, group, extra in guitars]


def quiet_part(song: ChoirSong, section: Section, sung: Sequence[Note], low: Sequence[Note],
                style: ChoirStyle) -> List[Voice]:
    building = section.kind == "build"
    out = [sung_voice(song, f"{section.tag}_bass", "male", bass_words(low), ("bass", -4.0 if building else -6.0, 0.0, 0.05),
                  vibrato=0.0)]
    solo: List[Note] = []
    if sung:
        near, other = (-12, "female") if section.solo == "male" else (0, "male")
        step = octave_for(sung, section.solo, near)
        solo = sung_by(section.solo, sung, near)
        place = ("lead", -3.0 if building else -4.0, 0.0, 0.13)
        out.append(sung_voice(song, f"{section.tag}_solo", section.solo, style.solo(solo, section.kind), place))
        if building:
            double = style.solo(sung_by(other, sung, near=step + 12 if other == "female" else step - 12), section.kind)
            out.append(sung_voice(song, f"{section.tag}_high", other, double, ("voices", -7.0, 0.45, 0.2), tint=0.4))
    for index, line in enumerate(other_lines(song, section, [sung, low])):
        body = ("child", "female")[index]
        notes = [(*note, DOO if note[2] < 2 else OOH) for note in sung_by(body, line, near=12)]
        place = ("voices", -13.0, (0.45, -0.45)[index], 0.2)
        out.append(sung_voice(song, f"{section.tag}_line{index}", body, notes, place))
    middle = section if building else Section((section.first + section.last + 1) // 2, section.last, section.kind)
    if sung:
        near = 60 + song.tonic % 12 if song.tonic < 8 else 48 + song.tonic
        out.append(_pad(song, "pad", "female", middle, near, solo,
                        ("voices", -12.0 if building else -16.0, -0.45, 0.25), -0.5))
    return out


def loud_part(song: ChoirSong, section: Section, sung: Sequence[Note], low: Sequence[Note],
              style: ChoirStyle, near: float = -12) -> List[Voice]:
    """Громкий кусок ведёт женский голос; ``near`` — около какого сдвига от написанного искать ему октаву."""
    out = [sung_voice(song, f"{section.tag}_bass", "male", bass_words(low), ("bass", 0.0, 0.0, 0.05), vibrato=0.0)]
    out += _amplified(song, section, low, style.guitars)
    if not sung:
        return out
    step = octave_for(sung, "female", near)
    solo = sung_by("female", sung, near)
    under = sung_by("male", sung, near=step - 12)
    half = (section.first + section.last) // 2 * song.per_bar
    above = [note for note in sung_by("child", sung, near=step + 12) if note[1] >= half - 2]
    for name, body, notes, place, vibrato in (("solo", "female", solo, ("lead", 2.0, 0.0, 0.13), 18.0),
                                              ("double", "male", under, ("voices", -1.0, -0.45, 0.2), 14.0),
                                              ("top", "child", above, ("voices", -5.0, 0.45, 0.2), 14.0)):
        out.append(sung_voice(song, f"{section.tag}_{name}", body, style.solo(notes, section.kind), place, vibrato=vibrato))
    out += [_pad(song, f"pad_{body}", body, section, start, solo, ("voices", -10.0, side, 0.3), side)
            for side, body, start in style.chorus]
    return out


def _intro_part(song: ChoirSong, section: Section, low: Sequence[Note], doubled: bool) -> List[Voice]:
    """Чистое вступление: бас и голоса партитуры как написано."""
    out = [sung_voice(song, f"{section.tag}_low", "male", bass_words(low), ("voices", -8.0, 0.0, 0.14), vibrato=6.0)]
    for index, line in enumerate(other_lines(song, section, [low]) or [moved(low, 7)]):
        body = ("male", "female")[index]
        out.append(sung_voice(song, f"{section.tag}_line{index}", body, bass_words(sung_by(body, line)),
                          ("voices", -9.0, (-0.45, 0.6)[index], 0.2), vibrato=6.0, tint=0.5))
    if doubled:  # рифф ещё и октавой выше
        out.append(sung_voice(song, f"{section.tag}_top", "female", bass_words(moved(low, 12)), ("voices", -9.0, 0.45, 0.2),
                          vibrato=6.0))
    return out


def section_beats(song: ChoirSong, sections: Sequence[Section]) -> Tuple[list, list]:
    """Рисунок битбокса потактно и громкость по кускам."""
    beats, levels = [], []
    for index, section in enumerate(sections):
        following = sections[index + 1].kind if index + 1 < len(sections) else ""
        size = section.last - section.first
        levels.append((section.first, *_SECTION_DB[section.kind]))
        if section.kind in ("intro", "build"):
            levels.append((section.last - 1, *{"intro": (-4, -30), "build": (-3, -11)}[section.kind]))
        kit, last, hats = {
            "intro": ("scratch", "fill" if following in ("riff", "loud") else "scratch", ""),
            "build": ("build", "last", "ticks"),
            "quiet": ("quiet", "last" if following == "loud" else "quiet", "ticks"),
        }.get(section.kind, ("groove", "groove", "open"))
        for turn in range(size):
            loud = hats == "open" and turn % 2 == 0
            beats += beat_bar(song, section.first + turn, last if turn == size - 1 else kit, "crash" if loud else hats,
                              turn)
    return beats, levels


def _score_plan(song: ChoirSong, style: ChoirStyle, seconds: float) -> ChoirPlan:
    first = late_start(song, lead_of(song))
    start = whole_start(song, first) - first * song.per_bar if song.words and first else -song.per_bar
    song = from_bar(song, first)
    lead = lead_of(song)
    bars, last = cut_at(song, lead, seconds), float("inf")
    if song.words:
        style = replace(style, solo=with_words(style.solo, song.words[0]))
        bars, last = whole_end(song, bars, SHORTEST_SECONDS, LONGEST_SECONDS) if bars < song.bars else (bars, last)
    lead = [note for note in lead if start <= note[1] < min(last, bars * song.per_bar)]
    riffs = bool(style.guitars)
    sections = sections_of(song, lead, bars)
    sections = split_intro(song, sections) if riffs else sections
    voices: List[Voice] = []
    for index, section in enumerate(sections):
        low = bass_notes(_bars_of(song, song.bass, section.first, section.last))
        sung = _lead_part(song, lead, sections, index)
        if section.kind == "intro":
            voices += _intro_part(song, section, low, riffs)
        elif section.kind in ("riff", "loud"):
            voices += loud_part(song, section, sung, low, style)
        else:
            voices += quiet_part(song, section, sung, low, style)
    beats, levels = section_beats(song, sections)
    return finished(song, bars, voices, beats, levels, style)


# ── Общее ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _ending(song: ChoirSong, bars: int, voices: Sequence[Voice], style: ChoirStyle) -> List[Voice]:
    """Последний аккорд — всем хором: солист берёт тонику, ближайшую к концу песни, ребёнок — октавой выше."""
    low = _pitches(song.tonic, *BODIES["male"])[0]
    leads = [voice.clip.notes[-1][0] for voice in voices if voice.group == "lead" and voice.clip.notes]
    last = leads[-1] if leads else low + 24
    top = min(_pitches(song.tonic, *BODIES["female"]), key=lambda midi: abs(midi - last))
    above = top + 12 if top + 12 <= BODIES["child"][1] else top
    chord = [("bass", "male", low, "bass", 0.0, 0.0), ("solo", "female", top, "lead", 0.0, 0.0),
             ("top", "child", above, "voices", -5.0, 0.45), *style.chord(song, low)]
    at, beats = bars * song.per_bar, float(song.per_bar)
    return [sung_voice(song, f"final_{name}", body, [(midi, at, beats, style.last)], (group, level, pan, 0.2),
                   vibrato=0.0 if group.startswith("amp") else 14.0)
            for name, body, midi, group, level, pan in chord]


def finished(song: ChoirSong, bars: int, voices: Sequence[Voice], beats: list, levels: list,
              style: ChoirStyle) -> ChoirPlan:
    """Готовый план: последний аккорд и удар под него; партии без нот не поются. Затакт поётся до первого такта."""
    sung = tuple(voice for voice in (*voices, *_ending(song, bars, voices, style)) if voice.clip.notes)
    plan = ChoirPlan(song, bars, sung, lead_in=max(0.0, -min(voice.at for voice in sung)))
    if not (style.beatbox and has_beat(song)):
        return plan
    return replace(plan, beats=(*beats, *beat_bar(song, bars, "hit", "splash")), beat_levels=(*levels, (bars, 0, -7)))


def arrange_choir(song: ChoirSong, style: str = "band", seconds: float = SCORE_SECONDS) -> ChoirPlan:
    """Песня → партии хора: кто, что и когда поёт. Руками не правится ничего."""
    if not song.melody:
        raise ValueError("нет мелодии — петь нечего")
    chosen = STYLES.get(style)
    if chosen is None:
        raise ValueError(f"стиля хора {style!r} нет, есть {', '.join(STYLES)}")
    if song.words:
        chosen = replace(chosen, last=AAH)
    plan = _theme_plan(song, chosen) if song.seconds(song.bars) < THEME_SECONDS else _score_plan(song, chosen, seconds)
    return words_forward(plan) if song.words else plan


# ── Слова ───────────────────────────────────────────────────────────────────────────────────────────────────────

def with_words(words: Callable[..., List[SungNote]], verse: Sequence[Tuple[float, Sound]]
               ) -> Callable[..., List[SungNote]]:
    """Те же слоги стиля ``words``, но на нотах, где в партитуре стоит слово, — оно, длиной как записано."""
    said = {round(at, 4): sound for at, sound in verse}

    def sung(notes: Sequence[Note], *kind: str) -> List[SungNote]:
        return [(*note, said[round(note[1], 4)]) if round(note[1], 4) in said else plain
                for note, plain in zip(notes, words(notes, *kind))]

    return sung


def words_forward(plan: ChoirPlan) -> ChoirPlan:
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


__all__ = ["ChoirStyle", "SCORE_SECONDS", "STYLES", "Section", "arrange_choir", "choir_style", "common_share",
           "cut_at", "finished", "harmony", "lead_of", "loud_part", "loud_runs", "other_lines", "pickup",
           "quiet_part", "section_beats", "sections_of", "split_intro", "sung_voice", "with_words", "words_forward"]
