"""Задания движку голоса Химеры (rob_box_project#5542): план хора → ``chimera render notes|beatbox|creature-score``.

Движок поёт каждую партию отдельной записью; одинаковые партии и такты битбокса — одно задание (:func:`plan_jobs`).
«Другой певец» (``Clip.tint``) — запись выше и быстрее на столько полутонов, сведение растягивает её обратно: высота и
темп возвращаются, а голосовой тракт остаётся крупнее. Партию зверя пишет :mod:`.creatures`. Звук и запуск процессов —
у робота.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Dict, Tuple

from ..arrange.choir import Beat, ChoirPlan, ChoirSong, Clip, Sound
from ..arrange.choir_beat import engine_bpm
from ..arrange.creatures import CREATURES
from .creatures import Speed, creature_score

#: Секунд до первой доли в записи партии и до первого удара в записи битбокса.
VOICE_LEAD_S = 0.4
BEAT_LEAD_S = 0.2
#: Короче движку петь нечего, доли.
MIN_NOTE_BEATS = 0.02


@dataclass(frozen=True)
class VoiceJob:
    """Одна запись: ``notes`` — ноты JSON-ом (``spec``), ``creature-score`` — события зверя, ``beatbox`` — рисунок в
    ``args``. ``speed`` — с какой скоростью сведение играет запись (:func:`.creatures.speeds`), пусто — как есть."""

    key: str
    kind: str  # notes | beatbox | creature-score
    args: Tuple[str, ...]
    spec: str = ""
    speed: Speed = ()

    @property
    def wav(self) -> str:
        """Куда движок пишет звук, от папки записей."""
        return f"{self.key}.wav" if self.spec else f"{self.key}/pattern.wav"

    def command(self) -> Tuple[str, ...]:
        """Аргументы ``chimera`` при рабочей папке записей."""
        head = (f"{self.key}.json", self.key) if self.spec else (self.key,)
        return ("render", self.kind, *head, *self.args, "--float")


def _syllable(sound: Sound) -> dict:
    def phones(text: str) -> list:
        return [{"ipa": text, "stress": 0}] if text else []

    if sound.raw:
        return json.loads(sound.raw)
    return {"text": sound.text, "onset": phones(sound.onset), "nucleus": {"ipa": sound.nucleus, "stress": 1},
            "coda": phones(sound.coda), "wordEnd": True, "phraseEnd": False}


def _key(kind: str, *parts: object) -> str:
    return kind[0] + hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def clip_job(clip: Clip, bpm: float) -> VoiceJob:
    """Партия → ноты движку подряд, между ними паузы (высота 0); партия зверя — события."""
    if clip.body in CREATURES:
        events, speed = creature_score(clip, 60.0 / bpm, VOICE_LEAD_S)
        return VoiceJob(_key("creature", events, speed), "creature-score", (), events, speed)
    size = 2 ** (clip.tint / 12)
    notes, syllables, clock = [], [], 0.0
    ordered = sorted(clip.notes, key=lambda note: note[1])
    for index, (midi, at, beats, sound) in enumerate(ordered):
        if index + 1 < len(ordered):
            beats = min(beats, ordered[index + 1][1] - at)
        if beats < MIN_NOTE_BEATS:
            continue
        if at > clock + 1e-6:
            notes.append([0, round(at - clock, 6)])
        notes.append([round(midi + clip.tint, 4), round(beats, 6)])
        syllables.append(_syllable(sound))
        clock = at + beats
    spec = json.dumps({"bpm": round(bpm * size, 6), "notes": notes, "syllables": syllables, "vibrato": clip.vibrato,
                       "t0": round(VOICE_LEAD_S / size, 6)}, ensure_ascii=False)
    return VoiceJob(_key("notes", clip.body, spec), "notes", (clip.body,), spec)


def beat_job(beat: Beat, song: ChoirSong) -> VoiceJob:
    """Такт битбокса → рисунок движку на один такт."""
    args = (beat.pattern, "male", f"{engine_bpm(song, beat.steps):g}", "1")
    return VoiceJob(_key("beatbox", *args), "beatbox", args)


def plan_jobs(plan: ChoirPlan) -> Dict[str, VoiceJob]:
    """Все записи плана по ключам: сколько бы раз партия ни звучала, поётся она один раз."""
    jobs = [clip_job(voice.clip, plan.song.bpm) for voice in plan.voices]
    jobs += [beat_job(beat, plan.song) for beat in plan.beats]
    return {job.key: job for job in jobs}


__all__ = ["BEAT_LEAD_S", "VOICE_LEAD_S", "VoiceJob", "beat_job", "clip_job", "plan_jobs"]
