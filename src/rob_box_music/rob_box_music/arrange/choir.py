"""Песня на голоса (rob_box_project#5542): ноты партитуры или рингтона → партии хора и рисунок битбокса.

Чистые функции без звука. На входе :class:`ChoirSong` — ``song_of_score`` (материал библиотеки партитур) или
``song_of_theme`` (мелодия рингтона с аккомпанементом ``harmonize``), на выходе :class:`ChoirPlan`: что поёт движок
голоса (:class:`Clip`), где это звучит (:class:`Voice`) и что отбивает битбокс (:class:`Beat`). Задания движку —
``render.chimera``, сведение — у робота.

Короткая тема — проходы (:data:`THEME_PASSES`): солист и бас → женский голос с подпевками → все вместе; одинаковые
партии проходов — один и тот же ``Clip``, движок поёт его один раз. Партитура — куски по два такта: вступление, тихие,
разгон, громкие; громкость куска — по высоте солиста, плотности нот и повторам фраз. Слова здесь не поются: слоги
подбирает ритм.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Sequence, Tuple

from .. import knowledge as kn
from ..material import ScoreMaterial, bar_beats
from .song import SongMaterial

Note = Tuple[float, float, float]  # (миди, доля, длина в долях)


@dataclass(frozen=True)
class Sound:
    """Слог: согласная, гласный, конец — знаки МФА, как их ждёт движок голоса."""

    text: str
    onset: str = ""
    nucleus: str = "ɑ"
    coda: str = ""
    raw: str = ""  # слог слова, как его разобрал движок (JSON): поётся он, остальное — только подпись


NA, NAH = Sound("na", "n"), Sound("nah", "n", "æ")
HEY, OH = Sound("hey", "h", "eɪ"), Sound("oh", "", "oʊ")
DUM, DA, BAH = Sound("dum", "d", "ʌ", "m"), Sound("da", "d"), Sound("bah", "b")
DOO, OOH, AAH = Sound("doo", "d", "u"), Sound("ooh", "", "u"), Sound("aah")
JOW, JUN = Sound("jow", "dʒ", "æ"), Sound("jun", "dʒ", "ʌ", "n")
LA = Sound("la", "l")

SungNote = Tuple[float, float, float, Sound]

#: Голос движка → удобный диапазон (миди).
BODIES: Mapping[str, Tuple[int, int]] = {"male": (40, 66), "female": (56, 81), "child": (64, 88)}
#: Диапазон баса: то же мужское тело, ниже солиста.
BASS_RANGE = (37, 60)
#: Тема короче — поётся проходами, длиннее — кусками, как партитура.
THEME_SECONDS = 25.0
#: Сколько звучит хор по теме, около.
THEME_TARGET_SECONDS = 30.0
#: Проходов темы → чем они отличаются: ``quiet`` — солист и бас, ``full`` — подпевки, ``break`` — без солиста.
THEME_PASSES: Mapping[int, Tuple[str, ...]] = {
    2: ("quiet", "loud"), 3: ("quiet", "full", "loud"), 4: ("quiet", "full", "break", "loud"),
}


@dataclass(frozen=True)
class ChoirSong:
    """Песня для голосов; доли — четверти, такт — ``per_bar`` долей (3/8 — полторы). Затакт мелодии — на долях меньше
    нуля."""

    bpm: float
    per_bar: float
    tonic: int
    mode: str
    melody: Tuple[Note, ...]
    bass: Tuple[Note, ...] = ()
    lines: Tuple[Tuple[Note, ...], ...] = ()  # голоса партитуры
    chords: Tuple[Tuple[float, float, Tuple[int, ...]], ...] = ()  # (доля, длина, звуки аккорда 0..11)
    phrases: Tuple[Tuple[int, int, int], ...] = ()  # (такт, тактов, повторов)
    pulse: float = 1.0  # долей в одном ударе такта: 6/8 — полторы

    @property
    def bars(self) -> int:
        """Тактов до последней ноты."""
        end = max(at + beats for _midi, at, beats in (*self.melody, *self.bass))
        return max(1, int(-(-(end - 1e-6) // self.per_bar)))

    @property
    def lead_in(self) -> float:
        """Сколько долей мелодия поёт до первого такта; 0 — затакта нет."""
        return max(0.0, -self.melody[0][1]) if self.melody else 0.0

    def seconds(self, bars: float) -> float:
        return bars * self.per_bar * 60.0 / self.bpm


@dataclass(frozen=True)
class Clip:
    """Что движок поёт одним куском: ноты от начала куска. ``tint`` — другой певец того же тела: крупнее (+) или
    мельче (−) на столько полутонов."""

    body: str
    notes: Tuple[SungNote, ...]
    vibrato: float = 14.0
    tint: float = 0.0


@dataclass(frozen=True)
class Voice:
    """Партия на своём месте: ``at`` — доля песни, с которой звучит ``clip``."""

    name: str
    clip: Clip
    at: float
    group: str  # bass | lead | voices | amp | amp_left | amp_right
    level_db: float
    pan: float = 0.0
    wet: float = 0.15


@dataclass(frozen=True)
class Beat:
    """Такт битбокса: ``pattern`` — знаки движка, ``steps`` на такт поровну."""

    kind: str  # kit | hats
    bar: int
    pattern: str
    steps: int


@dataclass(frozen=True)
class ChoirPlan:
    song: ChoirSong
    bars: int
    voices: Tuple[Voice, ...]
    beats: Tuple[Beat, ...] = ()
    beat_levels: Tuple[Tuple[int, float, float], ...] = ()  # (с какого такта, дБ бочки с малым, дБ тарелочек)
    under_lead: Tuple[Tuple[str, float], ...] = ()  # пока поёт солист: группа голосов, kit или hats → тише на дБ
    lead_in: float = 0.0  # долей затакта до первого такта: от него отсчитаны партии, битбокс и уровни

    @property
    def beats_total(self) -> float:
        """Долей с затактом и последним аккордом: он занимает такт после песни."""
        return self.lead_in + (self.bars + 1) * self.song.per_bar


# ── Песня из нот ────────────────────────────────────────────────────────────────────────────────────────────────

def _scale(mode: str) -> Tuple[int, ...]:
    return kn.SCALES.get(mode, kn.SCALES["major"])


#: Качество аккорда материала → полутонов до квинты; остальные — чистая.
_FIFTHS: Mapping[str, int] = {"dim": 6, "aug": 8}


def _heard(lines: Iterable[Sequence[Note]], size: float) -> Mapping[int, List[float]]:
    """Окно в ``size`` долей → сколько долей в нём звучит каждая ступень 0..11."""
    out: Dict[int, List[float]] = {}
    for line in lines:
        for midi, at, beats in line:
            slot = int(at // size)
            while slot * size < at + beats - 1e-6:
                shared = min(at + beats, (slot + 1) * size) - max(at, slot * size)
                out.setdefault(slot, [0.0] * 12)[int(midi) % 12] += shared
                slot += 1
    return out


def _heard_chord(weights: Sequence[float], root: int, quality: str, song_key: Tuple[int, str]) -> Tuple[int, int, int]:
    """Звуки аккорда по тому, что в партитуре правда звучит: терция — та, что слышна, не слышна — по ладу песни."""
    small, large = weights[(root + 3) % 12], weights[(root + 4) % 12]
    tonic, mode = song_key
    if max(small, large) > 0.4 and small != large:
        third = 3 if small > large else 4
    else:
        third = 3 if (root + 3 - tonic) % 12 in _scale(mode) else 4
    return root % 12, (root + third) % 12, (root + _FIFTHS.get(quality, 7)) % 12


def song_of_score(material: ScoreMaterial, default_bpm: int = kn.SONG_SCORE_BPM) -> ChoirSong:
    """Материал библиотеки партитур → песня для голосов; без темпа в партитуре — ``default_bpm``."""
    def line(events) -> Tuple[Note, ...]:
        return tuple((e.midi, float(e.beat), float(e.dur_beats)) for e in events)

    per_bar = bar_beats(material.meter)
    melody, bass = line((*material.pickup, *material.melody)), line(material.bass)
    lines = tuple(line(voice.events) for voice in material.voices)
    key = (material.key.root, material.key.mode)
    half, chords = per_bar / 2, []
    heard, silence = _heard((*lines, bass, melody), half), [0.0] * 12
    for span in material.chords:
        size = max(1, round(span.dur_beats / half))
        beats = span.dur_beats / size
        for step in range(size):
            at = span.beat + step * beats
            weights = heard.get(int((at + beats / 2) // half), silence)
            chords.append((at, beats, _heard_chord(weights, span.root_pc, span.quality, key)))
    top = {(at, midi) for midi, at, _beats in melody}
    if sum((at, midi) in top for midi, at, _beats in bass) > len(bass) / 2:  # один голос: бас повторил мелодию
        bass = tuple((36 + tones[0], at, beats) for at, beats, tones in chords)
    count, unit = material.meter
    pulse = 1.5 if unit == 8 and count % 3 == 0 else 1.0
    return ChoirSong(float(material.bpm or default_bpm), per_bar, *key, melody, bass, lines, tuple(chords),
                     tuple((p.bar, p.bars, p.repeats) for p in material.phrases), pulse=pulse)


def song_of_theme(material: SongMaterial) -> ChoirSong:
    """Мелодия рингтона с аккомпанементом ``harmonize`` → песня для голосов: один проход темы."""
    def line(rows) -> Tuple[Note, ...]:
        out, clock = [], 0.0
        for midi, beats in rows:
            if midi is not None:
                out.append((midi, clock, float(beats)))
            clock += float(beats)
        return tuple(out)

    chords = tuple((at, beats, tuple(int(midi) % 12 for midi in notes)) for notes, at, beats in line(material.pad))
    per_bar = float(material.per_bar)
    return ChoirSong(float(material.bpm), per_bar, material.root, material.mode, line(material.lead),
                     line(material.bass), (), chords, ((0, round(material.beats / per_bar), 1),))


# ── Ноты голосов ────────────────────────────────────────────────────────────────────────────────────────────────

def moved(notes: Sequence[Note], step: float) -> List[Note]:
    return [(midi + step, at, beats) for midi, at, beats in notes]


def octave_for(notes: Sequence[Note], body: str, near: float = 0) -> int:
    """Сдвиг на октавы, при котором голосу ``body`` удобнее всего; ``near`` — желаемый сдвиг при равенстве."""
    low, high = BODIES[body]
    length = sum(beats for _midi, _at, beats in notes)

    def cost(octave: int) -> float:
        outside = sum(beats for midi, _at, beats in notes if not low <= midi + octave <= high)
        return 4 * outside / length + 0.02 * abs(octave - near) / 12

    return min((-36, -24, -12, 0, 12, 24), key=cost)


def folded(notes: Sequence[Note], low: float, high: float) -> List[Note]:
    """Ноты вне ``low``–``high`` — октавой ближе, остальные как есть."""
    out = []
    for midi, at, beats in notes:
        while midi < low:
            midi += 12
        while midi > high:
            midi -= 12
        out.append((midi, at, beats))
    return out


def bass_notes(notes: Sequence[Note]) -> List[Note]:
    """Бас в мужском низу (:data:`BASS_RANGE`)."""
    return folded(notes, *BASS_RANGE)


def sung_by(body: str, notes: Sequence[Note], near: float = 0) -> List[Note]:
    """Линия голосом ``body``: вся — на октаве :func:`octave_for`, а ноты, которых у него нет, — октавой ближе."""
    return folded(moved(notes, octave_for(notes, body, near)), *BODIES[body]) if notes else []


def within(notes: Sequence[Note], first: float, last: float) -> List[Note]:
    """Ноты, которые начинаются на долях ``[first, last)``; конец — не дальше ``last``."""
    return [(midi, at, min(beats, last - at)) for midi, at, beats in notes if first <= at < last]


def bass_words(notes: Sequence[Note]) -> List[SungNote]:
    return [(midi, at, beats, DA if beats <= 0.3 else DUM) for midi, at, beats in notes]


def solo_words(notes: Sequence[Note], kind: str) -> List[SungNote]:
    """Слоги солиста: в разгоне «hey oh», иначе «na», на долгих — открытое «nah»."""
    if kind == "build":
        return [(*note, HEY if index % 2 == 0 else OH) for index, note in enumerate(notes)]
    return [(*note, NAH if note[2] >= 1 else NA) for note in notes]


def scat_words(notes: Sequence[Note]) -> List[SungNote]:
    """Слоги темы по её ритму: в беглой цепочке «да-ба», нота перед паузой — «дам», долгая — открытое «nah».
    Короткая нота перед паузой тянется в паузу: рингтон пишет отрывисто, голосу так петь незачем."""
    out: List[SungNote] = []
    running = 0
    for index, (midi, at, beats) in enumerate(notes):
        gap = notes[index + 1][1] - at - beats if index + 1 < len(notes) else beats
        if beats >= 1:
            sound, running = NAH, 0
        elif gap >= min(0.2, beats):
            sound, running = DUM, 0
        else:
            sound, running = (DA if running % 2 == 0 else BAH), running + 1
        out.append((midi, at, beats + 0.6 * max(0.0, min(gap, beats)), sound))
    return out


def riff_words(notes: Sequence[Note]) -> List[SungNote]:
    """«Гитара»: короткие ноты глушатся («jun»), длинные открыты («jow»)."""
    return [(midi, at, beats * (0.8 if beats <= 0.5 else 0.95), JUN if beats <= 0.5 else JOW)
            for midi, at, beats in notes]


def pads(song: ChoirSong, first: float, last: float, body: str, sound: Sound, start: float,
         avoid: Sequence[SungNote] = ()) -> List[SungNote]:
    """Долгие ноты подпевки: ближайший к прошлой ноте звук аккорда, который не занял голос ``avoid``."""
    low, high = BODIES[body]
    out: List[SungNote] = []
    near = start
    for at, beats, tones in song.chords:
        if not first <= at < last:
            continue
        beats = min(beats, last - at)
        taken = {int(midi) % 12 for midi, begin, length, _s in avoid if begin <= at < begin + length}
        free = [tone for tone in tones if tone not in taken] or list(tones)
        spots = [midi for midi in range(low, high + 1) if midi % 12 in free]
        midi = min(spots, key=lambda spot: (abs(spot - near), abs(spot - start)))
        if out and out[-1][0] == midi and abs(out[-1][1] + out[-1][2] - at) < 1e-6 and out[-1][2] < song.per_bar:
            out[-1] = (midi, out[-1][1], out[-1][2] + beats, sound)
        else:
            out.append((midi, at, beats, sound))
        near = midi
    return out


def clip_of(body: str, notes: Sequence[SungNote], origin: float, *, vibrato: float = 14.0,
            tint: float = 0.0) -> Clip:
    """Кусок от доли ``origin``; доли округлены — одинаковые партии дают равные куски."""
    sung = tuple((midi, round(at - origin, 4), round(beats, 4), sound) for midi, at, beats, sound in notes)
    return Clip(body, sung, vibrato, tint)
