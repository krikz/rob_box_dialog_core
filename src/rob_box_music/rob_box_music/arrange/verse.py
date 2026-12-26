"""Строка стиха → ритм (rob_box_project#5542): на какую долю ляжет каждый слог.

Ударный слог поётся на сильной доле, безударный — между ними; строка начинается с такта или затактом и кончается
вдохом. Место слогов ищет динамическое программирование по восьмым: цена — ударение не на своей доле и длительность не
по слогу. Слоги с ударениями даёт движок голоса (``chimera syllables``), здесь — чистые функции без звука.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Mapping, Sequence, Tuple

from .choir import Sound

#: Шаг сетки — восьмая, в долях.
STEP = 0.5
#: Знак ударения: ставится после ударного гласного.
STRESS_MARK = "\u0301"
#: Односложные слова, которые в песне почти всегда безударны.
LIGHT_WORDS: FrozenSet[str] = frozenset(
    "и а но да в с к на за по от до из не ни же бы ли то для под над при у о об со во ко что как мы ты я он вы мне нам "
    "нас вас их её ее это так вот уж лишь мой мои твой свой чтоб где кто "
    "the a an of to in and on is are my your our it we you i he she they for with be at so am was or but as".split())
#: Местоимения и частицы длиннее слога: ударение в них есть, но уступает соседнему — «приношу́ тебе ча́шку».
WEAK_WORDS: FrozenSet[str] = frozenset(
    "меня мною тебя тебе тобой тобою себя себе собой его ему её она они оно моя моё мою моей моим моих мои твоя твоё "
    "твою твоей твоим твоих твои своя своё свою своей своим своих свои наша наше нашу нашей нашим наших наши ваша ваше "
    "вашу вашей вашим ваших ваши ещё уже или чтобы если даже только когда куда это эта эту эти этот был была было "
    "были".split())
#: Ударность слога: ударный слог слова, односложное или слабое слово, служебное слово.
WORD_ACCENT, SHORT_ACCENT, LIGHT_ACCENT = 1.0, 0.55, 0.2


@dataclass(frozen=True)
class Syllable:
    """Слог строки: что поёт движок и насколько он ударный, 0..1."""

    sound: Sound
    accent: float
    word_end: bool = True


@dataclass(frozen=True)
class Meter:
    """Размер строки: такт из ``len(weights)`` восьмых, в строке ``bars`` тактов; ``weights`` — сила каждой, 0..1."""

    weights: Tuple[float, ...]
    bars: int

    @property
    def steps(self) -> int:
        return len(self.weights) * self.bars

    @property
    def per_bar(self) -> float:
        return len(self.weights) * STEP

    def weight(self, step: int) -> float:
        return self.weights[step % len(self.weights)]


#: Строка — два такта на четыре четверти.
COMMON = Meter((1.0, 0.0, 0.45, 0.05, 0.85, 0.0, 0.45, 0.1), 2)

#: Цена: ударный слог на слабой доле, безударный на сильной; за единицу разницы.
_ACCENT_LOST, _ACCENT_FALSE = 3.2, 2.6
#: Откуда строка начинается (восьмые от такта) → цена; ударный слог затактом не поётся.
_ENTRY: Mapping[int, float] = {-3: 0.9, -2: 0.35, -1: 0.25, 0: 0.0, 1: 0.8, 2: 0.6, 3: 1.4, 4: 1.6}
#: Восьмых на вдох в конце строки; столько же — самое малое — от последнего слога до затакта следующей.
BREATH = 2
#: За каждую лишнюю восьмую безударного слога внутри слова.
_DRAGGED = 0.5
#: За место слога, какое он уже занимает в похожей строке.
_SAME_PLACE = 0.7
_WAVE = 0.35  # разброс цен от зерна: другой ритм при равных
#: Русская «р» у движка — один удар языка, и в пении она пропадает: «утро» слышно как «уто». Короткая трель слышна.
_TAP, _TRILL = "ɾ", {"ipa": "r", "dur": 0.07}
#: «П», «т» и «к» движок произносит по-английски, с придыханием: «по степи» слышно как «к тебе». По-русски — без него.
_PLAIN = frozenset("ptk")
#: Мягкость движок показывает коротким «й» за твёрдой согласной: «п-йи». Язык у него умеет и мягкую артикуляцию, тогда
#: «й» лишнее: с ним «поле» слышно как «поре». Нужно оно только трели: «берёза» без него — как «бельоза». «Ч» и «щ»
#: мягкие сами. «Й» настоящее («семья») — без длительности.
_SOFT_GLIDE, _SOFT_ALREADY = {"ipa": "j", "dur": 0.025}, frozenset(("tʃ", "ʃ"))
#: Согласные русского слога занимают не больше этой доли времени от прошлого гласного: «пусть все» не съедает гласные.
_ONSET_SHARE = 0.5
#: «О» без ударения по-русски поётся как «а»: «харашо», «малако»; движок окает.
_ROUND, _OPEN = "o", "a"


def syllables_of(items: Sequence[Mapping[str, Any]]) -> Tuple[Syllable, ...]:
    """Ответ движка на строку → слоги с ударностью; вдох — только в конце строки. «О» без ударения — «а», если ударение
    слова отмечено: наугад движок ударяет первый слог, и «пилот» стал бы «пилатом»."""
    words: List[List[Mapping[str, Any]]] = [[]]
    for item in items:
        words[-1].append(item)
        if item.get("wordEnd"):
            words.append([])
    out: List[Syllable] = []
    for word in filter(None, words):
        known = len(word) == 1 or any(STRESS_MARK in _text(item) or "ё" in _text(item) for item in word)
        for item in word:
            sung = {**clear(item), "phraseEnd": item is items[-1]}
            if known and _reduced(item, item is word[-1]):
                sung["nucleus"] = {**sung["nucleus"], "ipa": _OPEN}
            sound = Sound(str(item["text"]), raw=json.dumps(sung, ensure_ascii=False))
            out.append(Syllable(sound, _accent(word, item), item is word[-1]))
    return tuple(out)


def _accent(word: Sequence[Mapping[str, Any]], item: Mapping[str, Any]) -> float:
    plain = "".join(map(_text, word)).replace(STRESS_MARK, "").strip()
    if len(word) == 1:
        return LIGHT_ACCENT if plain in LIGHT_WORDS else SHORT_ACCENT
    if item["nucleus"].get("stress") != 1:
        return 0.0
    return SHORT_ACCENT if plain.split(" ")[-1] in WEAK_WORDS else WORD_ACCENT  # предлог приклеен: «к тебе»


def _text(item: Mapping[str, Any]) -> str:
    return str(item["text"]).lower()


def _russian(item: Mapping[str, Any]) -> bool:
    return any("а" <= letter <= "я" or letter == "ё" for letter in _text(item))


def _reduced(item: Mapping[str, Any], last: bool) -> bool:
    """Русское «о» без ударения. Голое «о» в конце слова так и поётся: «радио», «о тебе».

    Замер 26.12 на 28 куплетах рэпа: слышно 302 слова из 592, было 276. «Е» как «и» («миня») ничего не прибавило."""
    bare = last and not item["onset"] and not item["coda"]
    return _russian(item) and item["nucleus"]["ipa"] == _ROUND and not item["nucleus"].get("stress") and not bare


def clear(item: Mapping[str, Any]) -> Dict[str, Any]:
    """Русский слог, который разберёт слушатель: согласные — по-русски (:func:`_pronounced`), и гласный ими не съеден.
    Товарищ Шифу сравнил 26.12 на слух: «однозначно лучше»."""
    if not _russian(item):
        return dict(item)
    return {**item, **{part: _pronounced(item[part]) for part in ("onset", "coda")}, "onsetShare": _ONSET_SHARE}


def _pronounced(sounds: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Согласные подряд: «р» — трелью, глухие взрывные — без придыхания, мягкие, кроме неё, — мягко, а не с «й»."""
    out: List[Mapping[str, Any]] = []
    for sound in sounds:
        if out and dict(sound) == _SOFT_GLIDE and out[-1] != _TRILL:
            if out[-1]["ipa"] not in _SOFT_ALREADY:
                out[-1] = {**out[-1], "palatalized": True}
        elif sound["ipa"] == _TAP:
            out.append(_TRILL)
        else:
            out.append({**sound, "aspirated": False} if sound["ipa"] in _PLAIN else sound)
    return out


def line_steps(line: Sequence[Syllable], meter: Meter, chance: random.Random, like: Sequence[int] = (),
               after: Sequence[int] = (), pull: float = _SAME_PLACE) -> Tuple[int, ...]:
    """Восьмая от начала строки, на которой вступает каждый слог; отрицательные — затакт.

    ``like`` — места слогов похожей строки или ноты мелодии: их занимают охотнее, насколько — ``pull``, и напев
    узнаётся. ``after`` — места слогов прошлой строки: затакт не наступает ей на конец.
    """
    steps = meter.steps
    known = frozenset(like)
    wave = {(index, at): chance.uniform(0.0, _WAVE) for index in range(len(line)) for at in range(min(_ENTRY), steps)}
    mean = (steps - BREATH - 1) / max(1, len(line))

    def place(index: int, at: int) -> float:
        kept = pull if at in known else 0.0
        return _accent_cost(line[index].accent, meter.weight(at)) + wave[index, at] - kept

    free = after[-1] - steps + BREATH if after else min(_ENTRY)
    costs = {at: extra + place(0, at) for at, extra in _ENTRY.items()
             if at >= max(0, free) or (at >= free and line[0].accent < SHORT_ACCENT)}
    came: List[Dict[int, int]] = []
    for index in range(1, len(line)):
        left = len(line) - 1 - index
        best: Dict[int, float] = {}
        back: Dict[int, int] = {}
        for at in range(min(costs) + 1, steps - left):
            options = [(cost + _length_cost(line[index - 1], at - before, mean), before)
                       for before, cost in costs.items() if before < at]
            if options:
                cost, back[at] = min(options)
                best[at] = cost + place(index, at)
        costs = best
        came.append(back)
    last = min(costs, key=lambda at: costs[at] + _ending_cost(at, steps, line[-1].accent))
    path = [last]
    for back in reversed(came):
        path.append(back[path[-1]])
    return tuple(reversed(path))


def _accent_cost(accent: float, weight: float) -> float:
    """Ударение не на своей доле: «дОброе» со слабой доли терпимо, «добрОе» с сильной — нет, на второй четверти — да."""
    return _ACCENT_LOST * (accent - weight) if accent > weight else _ACCENT_FALSE * (weight - accent) ** 2.5


def _length_cost(syllable: Syllable, length: int, mean: float) -> float:
    """Длительность не по слогу: ударный тянется дольше безударного, слово внутри не рвётся."""
    wanted = mean * (1.35 if syllable.accent >= SHORT_ACCENT else 0.8)
    cost = 0.55 * abs(math.log2(length / wanted))
    if syllable.accent < SHORT_ACCENT and not syllable.word_end:
        cost += _DRAGGED * (length - 1)
    return cost + 0.8 * max(0, length - 4)


def _ending_cost(at: int, steps: int, accent: float) -> float:
    """Последний слог: ближе к концу — нет вдоха, намного раньше — дыра до следующей строки."""
    room = steps - at
    rest = BREATH + (2 if accent >= SHORT_ACCENT else 1)
    return 1.4 * max(0, rest - room) + 0.3 * max(0, room - rest - 2)


__all__ = ["BREATH", "COMMON", "Meter", "STEP", "STRESS_MARK", "Syllable", "clear", "line_steps", "syllables_of"]
