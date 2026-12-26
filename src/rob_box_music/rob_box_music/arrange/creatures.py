"""Зверь в песне хора (rob_box_project#5542): солирует он или зайдёт гостем на вступление и проигрыш.

Кроме людей, у движка голоса есть птица, тюлень, аллигатор и слон — каждый со своей гортанью и своим диапазоном. Слов
они не знают, поют мелодию. Кого просят солистом («спой калинку аллигатором»), ставит :func:`led_by`; ``ZOO`` — хор
зверей: мелодию ведёт птица, вторит ей тюлень, бас у аллигатора. Слово Шифу 26.12.2026: «надо, чтобы он их использовал
по желанию, но не всегда одни и те же» — в обычной песне зверь поёт там, где нет слов (:func:`with_guest`), в рэпе
подаёт голос между куплетами (:func:`with_call`); кто из них — решает робот.
Как зверь тянет ноту и чем её украшает — задание движку, :mod:`..render.creatures`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import FrozenSet, List, Mapping, Sequence, Tuple

from .choir import AAH, ChoirPlan, Clip, Voice, folded, moved

#: Хор зверей — не один зверь, а все.
ZOO = "zoo"
#: Голос повторяет солиста, если у них общая хотя бы такая доля нот — и его, и солиста, пока голос звучит. При звере
#: он лишний.
SAME_RHYTHM = 0.7
#: Солист-зверь не тише этого, дБ: в песне без слов солисты-люди поют вровень с хором, а его просили услышать.
SOLO_DB = 5.0
#: Гостю отдают место, где мелодии хотя бы столько нот; вступление он ведёт громче голосов на столько дБ.
GUEST_NOTES, GUEST_DB = 4, 3.0
#: Выкрик зверя в рэпе: полутонов от тоники, доля, длина — «та-даа»; сколько долей он занимает с отступами и громкость.
CALL: Tuple[Tuple[float, float, float], ...] = ((0.0, 0.0, 0.5), (7.0, 0.5, 1.25))
CALL_ROOM, CALL_LEAD, CALL_DB = 2.25, 0.25, 7.0


@dataclass(frozen=True)
class Creature:
    """Зверь движка: где ему петь (миди), насколько он мельче настоящего (полутонов, ``Clip.tint``) и громкость, дБ."""

    low: int
    high: int
    tint: float = 0.0
    level_db: float = 0.0
    bass: bool = False  # поёт внизу: бас хора ему мешает


#: Имя в движке → зверь. Аллигатор движка выше 120 Гц не поёт — поёт мелкий: его нижнюю октаву колонка робота отдаёт.
CREATURES: Mapping[str, Creature] = MappingProxyType({
    "songbird": Creature(79, 101, level_db=-3.0),
    "seal": Creature(52, 79, level_db=-1.0),
    "alligator": Creature(35, 54, tint=-7.0, level_db=4.0, bass=True),
    "elephant": Creature(53, 77, level_db=1.0),
})
#: Хор зверей: роль голоса → кто её поёт.
_ZOO_CAST: Mapping[str, str] = MappingProxyType({"lead": "songbird", "second": "seal", "bass": "alligator"})


def led_by(plan: ChoirPlan, creature: str) -> ChoirPlan:
    """Та же раскладка, где солист — ``creature`` (или все звери, :data:`ZOO`)."""
    leads = [voice for voice in plan.voices if voice.group == "lead"]
    voices: List[Voice] = []
    for voice in plan.voices:
        role = _role(voice, leads)
        singer = _ZOO_CAST.get(role) if creature == ZOO else creature if role == "lead" else None
        if singer:
            loud = max(voice.level_db, SOLO_DB) if role == "lead" else voice.level_db
            voices.append(sung_by_creature(replace(voice, level_db=loud), singer))
        elif role != "second" and not (role == "bass" and creature != ZOO and CREATURES[creature].bass):
            voices.append(voice)
    return replace(plan, voices=tuple(voices), under_lead=())


def with_guest(plan: ChoirPlan, creature: str) -> ChoirPlan:
    """Та же песня, где ``creature`` поёт мелодию без слов: вступление и проигрыш, а в песне совсем без слов — через
    кусок, начиная со второго. Негде — песня как есть."""
    spots = [voice for voice in plan.voices if _wordless_tune(voice)]
    if not any(sound.raw for voice in plan.voices for *_note, sound in voice.clip.notes):
        spots = spots[1::2]
    taken = {spot.name for spot in spots}
    doubles = {voice.name for voice in plan.voices
               if voice.name not in taken and not _opening(voice) and _role(voice, spots) == "second"}
    return replace(plan, voices=tuple(_guest(voice, creature) if voice.name in taken else voice
                                      for voice in plan.voices if voice.name not in doubles))


def with_call(plan: ChoirPlan, creature: str) -> ChoirPlan:
    """Рэп хором (:func:`.rap_crew.crew_rap`), где ``creature`` подаёт голос, пока никто не читает."""
    call = tuple((60.0 + plan.song.tonic + up, at, beats, AAH) for up, at, beats in CALL)
    calls = [Voice(f"call{number}", Clip("male", call), spot, "voices", CALL_DB)
             for number, spot in enumerate(_silences(plan))]
    return replace(plan, voices=(*plan.voices, *(sung_by_creature(one, creature) for one in calls)))


def _silences(plan: ChoirPlan) -> List[float]:
    """Доли, с которых есть место выкрику: вплотную перед первой строкой, между кусками и сразу после последней."""
    read = sorted((voice.at + at, voice.at + at + beats) for voice in plan.voices if voice.group in ("lead", "voices")
                  for _midi, at, beats, sound in voice.clip.notes if sound.raw)
    if not read:
        return []
    spots, ends = [read[0][0] - CALL_ROOM], read[0][1]
    for start, end in read:
        if start - ends >= CALL_ROOM + CALL_LEAD:
            spots.append(ends + CALL_LEAD)
        ends = max(ends, end)
    return [spot for spot in (*spots, ends + CALL_LEAD) if spot >= 0]


def _wordless_tune(voice: Voice) -> bool:
    """Голос ведёт мелодию без слов: солист куска или верхний голос вступления; последний аккорд — не мелодия."""
    leads = voice.group == "lead" or (_opening(voice) and voice.clip.body == "female")
    return (leads and len(voice.clip.notes) >= GUEST_NOTES and voice.clip.body not in CREATURES
            and not any(sound.raw for *_note, sound in voice.clip.notes))


def _opening(voice: Voice) -> bool:
    return voice.group == "voices" and voice.name.startswith("intro")


def _guest(voice: Voice, creature: str) -> Voice:
    sung = sung_by_creature(voice, creature)
    return replace(sung, level_db=sung.level_db + GUEST_DB, pan=0.0) if _opening(voice) else sung


def _role(voice: Voice, leads: Sequence[Voice]) -> str:
    """Солист, бас, повторяет солиста (``second``) или остальное."""
    if voice.group in ("lead", "bass"):
        return voice.group
    chord = voice.group != "voices" or voice.name.startswith("final")  # последний аккорд держат все
    return "second" if not chord and any(_repeats(voice, lead) for lead in leads) else "rest"


def _repeats(voice: Voice, lead: Voice) -> bool:
    starts, last = _starts(voice), voice.clip.notes[-1]
    sung = {at for at in _starts(lead) if min(starts) <= at < voice.at + last[1] + last[2]}
    return len(starts & sung) >= SAME_RHYTHM * max(len(starts), len(sung))


def _starts(voice: Voice) -> FrozenSet[float]:
    return frozenset(round(voice.at + note[1], 2) for note in voice.clip.notes)


def sung_by_creature(voice: Voice, name: str) -> Voice:
    """Та же партия голосом зверя: вся — на октаве, где ему удобнее, ноты за краем — октавой ближе."""
    creature = CREATURES[name]
    notes = [(midi, at, beats) for midi, at, beats, _sound in voice.clip.notes]
    sung = folded(moved(notes, _octave(notes, creature)), creature.low, creature.high)
    sounds = [sound for *_note, sound in voice.clip.notes]
    clip = Clip(name, tuple((*note, sound) for note, sound in zip(sung, sounds)), 0.0, creature.tint)
    return replace(voice, clip=clip, level_db=voice.level_db + creature.level_db)


def _octave(notes: Sequence[Tuple[float, float, float]], creature: Creature) -> int:
    """Сдвиг на октавы, при котором за край диапазона уходит меньше всего; при равных — ближе к его середине."""
    middle = (creature.low + creature.high) / 2
    centre = sum(midi * beats for midi, _at, beats in notes) / sum(beats for _midi, _at, beats in notes)

    def cost(step: int) -> Tuple[float, float]:
        outside = sum(beats for midi, _at, beats in notes if not creature.low <= midi + step <= creature.high)
        return round(outside, 3), abs(centre + step - middle)

    return min(range(-48, 61, 12), key=cost)


__all__ = ["CREATURES", "Creature", "ZOO", "led_by", "sung_by_creature", "with_call", "with_guest"]
