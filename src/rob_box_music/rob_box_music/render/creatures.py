"""Партия зверя → события движку (``chimera render creature-score``, rob_box_project#5542).

Зверь поёт не слогами, а ручками: высота, дыхание и у каждого ещё своё (:data:`_HANDS`). Птица влетает в ноту сверху и на
долгих даёт трель, тюлень пульсирует шестнадцатыми и роняет конец фразы на октаву, аллигатор к концу ноты срывается в рык.
Слон трубит одной высотой — его хобот отзывается около :data:`TRUNK_HZ`, — поэтому ноты у него делает скорость записи:
сведение проигрывает её медленнее во столько раз, во сколько нота ниже (:func:`speeds`).
"""

from __future__ import annotations

import json
import math
from types import MappingProxyType
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Sequence, Tuple

from ..arrange.choir import Clip

#: Высота, на которой трубит хобот слона, Гц.
TRUNK_HZ = 862.0
#: Дыхание кончается раньше ноты на столько секунд: повтор той же ноты слышно отдельно. Короче второго нота не бывает.
BREAK_S, SHORTEST_S = 0.05, 0.04
#: С какой длины нота долгая, секунд, и пауза, после которой фраза кончилась.
LONG_S, PHRASE_GAP_S = 0.45, 0.3
#: Сколько писать после последней ноты: дыхание гаснет не сразу.
TAIL_S = 0.4

Event = Dict[str, Any]
#: Скорость записи: с какой секунды песни и во сколько раз быстрее.
Speed = Tuple[Tuple[float, float], ...]


class Tone(NamedTuple):
    """Нота на записи движка: дыхание от ``start`` до ``stop``, секунд, высота, Гц; ``last`` — ею кончается фраза,
    ``step`` — шестнадцатая, секунд."""

    start: float
    stop: float
    pitch: float
    last: bool
    step: float

    @property
    def long(self) -> bool:
        return self.stop - self.start >= LONG_S

    def at(self, share: float) -> float:
        """Секунда записи на доле ``share`` ноты."""
        return self.start + share * (self.stop - self.start)


def hertz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def tones(clip: Clip, beat_s: float, lead_s: float) -> List[Tone]:
    """Ноты партии. ``Clip.tint`` учтён: мелкий зверь пишется ниже и медленнее, а сведение вернёт высоту и темп."""
    size = 2 ** (clip.tint / 12)
    ordered = sorted(clip.notes, key=lambda note: note[1])
    after = [note[1] for note in ordered[1:]] + [math.inf]
    out: List[Tone] = []
    for (midi, at, beats, _sound), following in zip(ordered, after):
        ends = min(at + beats, following)
        start, stop = lead_s + at * beat_s, lead_s + max(ends * beat_s - BREAK_S, at * beat_s + SHORTEST_S)
        last = (following - ends) * beat_s >= PHRASE_GAP_S
        out.append(Tone(start / size, stop / size, hertz(midi) * size, last, beat_s / 4 / size))
    return out


def _set(at: float, **values: float) -> Event:
    return {"t": at, "set": values}


def _bird(tone: Tone) -> List[Event]:
    """Влетает на большую терцию выше; на долгих — трель на тон, чем дальше, тем чаще; в конце срывается вниз."""
    out = [_set(tone.start, pitch=tone.pitch * 1.26, gate=1.0), _set(tone.start + 0.025, pitch=tone.pitch)]
    at, step, up = tone.at(0.45), 0.045, True
    while tone.long and at < tone.stop - 0.06:
        out.append(_set(at, pitch=tone.pitch * (1.122 if up else 1.0)))
        at, step, up = at + step, max(0.03, step * 0.96), not up
    return out + [_set(tone.stop, gate=0.0, pitch=tone.pitch * 0.8)]


def _seal(tone: Tone) -> List[Event]:
    """Пульс шестнадцатыми; долгий конец фразы падает на октаву, а пульс замедляется — так поёт тюлень Уэдделла."""
    rate = min(60.0, 1 / tone.step)
    out = [_set(tone.start, pitch=tone.pitch * 0.94, gate=1.0, pulse=0.55 if tone.long else 0.12, pulseRate=rate),
           _set(tone.start + 0.03, pitch=tone.pitch)]
    if tone.long and tone.last:
        out += [_set(tone.at(0.6 + 0.045 * step), pitch=tone.pitch * 2 ** (-step / 8), pulseRate=rate * 2 ** (-step / 8))
                for step in range(1, 9)]
    return out + [_set(tone.stop, gate=0.0)]


def _alligator(tone: Tone) -> List[Event]:
    """Держит ноту ровно, а к концу долгой срывается в рык."""
    out = [_set(tone.start, pitch=tone.pitch, chaos=0.12, gate=1.0)]
    if tone.long:
        out.append(_set(tone.at(0.55), chaos=0.75 if tone.last else 0.4))
    return out + [_set(tone.stop, gate=0.0)]


def _elephant(tone: Tone) -> List[Event]:
    """Трубит; долгий конец фразы — с надрывом."""
    out = [_set(tone.start, chaos=0.0, gate=1.0)]
    if tone.long and tone.last:
        out.append(_set(tone.at(0.6), chaos=0.5))
    return out + [_set(tone.stop, gate=0.0)]


#: Зверь → ручки, которые стоят всю песню, и как он берёт ноту.
_HANDS: Mapping[str, Tuple[Mapping[str, float], Callable[[Tone], List[Event]]]] = MappingProxyType({
    "songbird": ({"voices": 0.0, "drive": 0.22, "purity": 0.85, "gape": 0.6}, _bird),
    "seal": ({"bright": 0.55, "rough": 0.03, "mouth": 0.45, "duty": 0.7}, _seal),
    "alligator": ({"pressure": 24.0, "mouth": 0.4}, _alligator),
    "elephant": ({"mode": 1.0, "lipPitch": 760.0, "pressure": 26.0}, _elephant),
})


def speeds(creature: str, played: Sequence[Tone]) -> Speed:
    """С какой скоростью играть запись, чтобы вышли ноты; пусто — как записано. Меняется она в паузе перед нотой."""
    if creature != "elephant":
        return ()
    return tuple((tone.start - BREAK_S / 2, tone.pitch / TRUNK_HZ) for tone in played)


def recorded(at: float, speed: Speed) -> float:
    """Секунда записи, которая прозвучит на секунде песни ``at``."""
    begins = [begin for begin, _rate in speed] + [math.inf]
    heard = min(at, begins[0])
    for (begin, rate), end in zip(speed, begins[1:]):
        heard += max(0.0, min(at, end) - begin) * rate
    return heard


def creature_score(clip: Clip, beat_s: float, lead_s: float) -> Tuple[str, Speed]:
    """Партия зверя ``clip.body`` → задание движку (JSON) и скорость записи (:func:`speeds`); первая доля — на секунде
    ``lead_s``."""
    hands, take = _HANDS[clip.body]
    played = tones(clip, beat_s, lead_s)
    speed = speeds(clip.body, played)
    events = [_set(0.0, **hands, gate=0.0), *(event for tone in played for event in take(tone))]
    timed = [{"t": round(recorded(event["t"], speed), 4),
              "set": {name: round(value, 4) for name, value in event["set"].items()}} for event in events]
    return json.dumps({"creature": clip.body, "seconds": round(recorded(played[-1].stop + TAIL_S, speed), 3),
                       "events": sorted(timed, key=lambda event: event["t"])}), speed


__all__ = ["Speed", "TRUNK_HZ", "Tone", "creature_score", "hertz", "recorded", "speeds", "tones"]
