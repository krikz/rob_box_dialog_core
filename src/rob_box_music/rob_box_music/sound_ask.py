"""Темп и тональность, которые человек назвал сам (rob_box_project#3845): «130 BPM», «в ля миноре», промт диджею с
«BPM 124.5» и «C Major / E Phrygian».

Названное словами важнее решённого моделью и таблицами: его держат образ сета (:mod:`set_image`), план синта
(:func:`set_plan.seeded_plan`) и выбор готовых треков (:func:`source.set_cache`). Темой сета эти слова не бывают
(:func:`blank_sound`). Здесь только разбор текста — без сети и модели. Ноты, MIDI и приёмы сведения не разбираются: о
них говорит вызывающий.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Dict, List, Mapping, Optional, Sequence, Tuple

from . import knowledge as kn

if TYPE_CHECKING:
    from .set_image import SetSound

#: Тоника 0–11 и лад (ключ :data:`MODE_STEPS`).
Key = Tuple[int, str]

#: Лад → ступень мажорной гаммы, с которой он строится (полутонов): C major, E phrygian и A minor — одни и те же ноты.
MODE_STEPS: Mapping[str, int] = {"major": 0, "dorian": 2, "phrygian": 4, "lydian": 5, "mixolydian": 7, "minor": 9}
#: Слово лада → ключ :data:`MODE_STEPS`; русские — основы, окончание — :data:`_ENDING`.
_MODE_WORDS: Mapping[str, str] = {
    **{mode: mode for mode in MODE_STEPS}, "ionian": "major", "aeolian": "minor", "maj": "major", "min": "minor",
    **kn.KEY_TITLE_MODES, **kn.KEY_MODE_STEMS, "дорийск": "dorian", "фригийск": "phrygian",
    "миксолидийск": "mixolydian", "лидийск": "lydian"}
_SIGNS: Mapping[str, int] = {"#": 1, "♯": 1, "sharp": 1, "b": -1, "♭": -1, "flat": -1, **kn.KEY_SIGN_WORDS}
#: Тоника и лад словами для человека; чёрные клавиши — диезами.
_NOTE_SAID: Mapping[int, str] = {
    **{root + 1: f"{note} диез" for note, root in kn.KEY_NOTE_WORDS.items()},
    **{root: note for note, root in kn.KEY_NOTE_WORDS.items()}}
_MODE_SAID: Mapping[str, str] = {"major": "мажор", "minor": "минор", "dorian": "дорийский", "phrygian": "фригийский",
                                 "lydian": "лидийский", "mixolydian": "миксолидийский"}

#: Готовый трек играет сет в названном темпе, если отличается не больше, чем на столько BPM: дека его не растягивает.
NEAR_BPM = 3

#: Числа темпа словами: распознавание речи пишет «сто тридцать ударов в минуту»; именительный и родительный.
_SPOKEN: Mapping[str, int] = {word: value for value, words in {
    1: "один одного", 2: "два двух", 3: "три трех", 4: "четыре четырех", 5: "пять пяти", 6: "шесть шести",
    7: "семь семи", 8: "восемь восьми", 9: "девять девяти", 10: "десять десяти", 11: "одиннадцать одиннадцати",
    12: "двенадцать двенадцати", 13: "тринадцать тринадцати", 14: "четырнадцать четырнадцати",
    15: "пятнадцать пятнадцати", 16: "шестнадцать шестнадцати", 17: "семнадцать семнадцати",
    18: "восемнадцать восемнадцати", 19: "девятнадцать девятнадцати", 20: "двадцать двадцати",
    30: "тридцать тридцати", 40: "сорок сорока", 50: "пятьдесят пятидесяти", 60: "шестьдесят шестидесяти",
    70: "семьдесят семидесяти", 80: "восемьдесят восьмидесяти", 90: "девяносто девяноста", 100: "сто ста",
    200: "двести двухсот"}.items() for word in words.split()}
_SPOKEN_WORD = "|".join(sorted(_SPOKEN, key=len, reverse=True)).replace("е", "[её]")
_SPOKEN_RUN = re.compile(rf"\b(?:{_SPOKEN_WORD})(?:[ -](?:{_SPOKEN_WORD}))*\b", re.IGNORECASE)

_NUMBER = r"\d{2,3}(?:[.,]\d+)?"
#: Число или отрезок «120–130»; кусок дроби («83/4»), даты или слова числом темпа не бывает.
_SPAN = rf"(?<![\w.,/])({_NUMBER})(?:[^\S\n]*[-–—][^\S\n]*({_NUMBER}))?(?![\d/])"
_BPM = r"(?:bpm|бпм|би[ -]?пи[ -]?эм)"
_UNIT = rf"(?:{_BPM}|(?:уд(?:ар\w*|\.)?|бит(?:а|ов)?)\s*(?:в|/)\s*мин\w*)"
_TEMPO_BEFORE_UNIT = re.compile(rf"{_SPAN}[\s-]*{_UNIT}", re.IGNORECASE)
#: Пробелы после числа — место его слов («темп сто двадцать»): см. :func:`_figures`.
_TEMPO_AFTER_UNIT = re.compile(rf"\b{_BPM}\W{{0,4}}{_SPAN} *", re.IGNORECASE)
#: «темп 130», «в темпе около 130»; «темп на 20 процентов выше», «темп держи 90 минут», «темп 90-х» — не темп.
_TEMPO_WORD = re.compile(rf"\b(?:темп(?:а|у|ом|е)?|tempo)\b\W{{0,3}}(?:[^\W\d]+\W{{1,3}}){{0,2}}?{_SPAN}"
                         r"(?!-?[^\W\d]|\s*(?:%|проц|мин|час|сек|трек)) *", re.IGNORECASE)

_ENDING = r"(?:а|е|у|ом|ий|ого|ому|им)?\b"
_MODE = rf"({'|'.join(sorted(_MODE_WORDS, key=len, reverse=True))}){_ENDING}"
_NOTE = r"(#|♯|♭|b|[- ]?sharp|[- ]?flat)?"
#: «C# minor», «E Phrygian», «D♭ мажор», «a minor»; «with a minor twist» — артикль, «C5 Major» — нота арпеджио.
_KEY_LATIN = re.compile(rf"(?<![\w#♯♭])([A-Gb-g]|(?<![A-Za-z] )a)(?i:{_NOTE}[ -]?{_MODE})")
#: «ля минор», «си-бемоль мажоре», «ми фригийский»; «от мажора до минора» — не тональность.
_KEY_RUSSIAN = re.compile(rf"\b(?!до[ -](?:мажор|минор)а\b)({'|'.join(kn.KEY_NOTE_WORDS)})"
                          rf"(?:[ -]({'|'.join(kn.KEY_SIGN_WORDS)}))?[ -]{_MODE}", re.IGNORECASE)
#: «key: F#m», «тональность C/E»: без слова лада — мажор, с «m» — минор.
_KEY_SHORT = re.compile(rf"\b(?i:key(?:\s+of)?|тональност\w*)\W{{0,4}}([A-G]){_NOTE}(m)?(?=\s*(?:[,.;/|)\n]|$))")
#: Слова при названном темпе и тональности: «в темпе около 125 BPM», «в тональности ля минор».
_SOUND_WORD = re.compile(rf"\b(?:темп(?:а|у|ом|е)?|tempo|{_BPM}|тональност\w*|key(?:\s+of)?|около|примерно|где-то)\b",
                         re.IGNORECASE)


@dataclass(frozen=True)
class SoundAsk:
    """Звук сета словами человека: ``bpm`` — темп в :data:`knowledge.BPM_RANGE` (не назван — ``None``), ``keys`` —
    тональности по порядку в тексте, первая — главная. Ничего не названо — ``False``."""

    bpm: Optional[int] = None
    keys: Tuple[Key, ...] = ()

    def __bool__(self) -> bool:
        return self.bpm is not None or bool(self.keys)

    @property
    def tags(self) -> str:
        """Названное словами генератора музыки: «125 BPM, C major»."""
        key = [f"{kn.ROOTS[root]} {mode}" for root, mode in self.keys[:1]]
        return ", ".join(([] if self.bpm is None else [f"{self.bpm} BPM"]) + key)

    @property
    def words(self) -> str:
        """Названное словами для человека: «темп 125 и тональность до мажор»."""
        key = [f"тональность {_NOTE_SAID[root]} {_MODE_SAID[mode]}" for root, mode in self.keys[:1]]
        return " и ".join(([] if self.bpm is None else [f"темп {self.bpm}"]) + key)

    def over(self, sound: "SetSound") -> "SetSound":
        """Звук ``sound``, в котором темп и тональность, названные человеком, — его."""
        root, mode = self.keys[0] if self.keys else (sound.root, sound.mode)
        return replace(sound, bpm=self.bpm or sound.bpm, root=root, mode=mode)

    def key_in(self, modes: Sequence[str]) -> Optional[Key]:
        """Тональность для стиля с ладами ``modes``: первая названная, чей лад стиль играет; такой нет — первый лад
        стиля на тех же нотах (C major у синтвейва — A minor). Не названа — ``None``."""
        named = next((key for key in self.keys if key[1] in modes), None)
        if named is not None or not self.keys:
            return named
        return (_parent(self.keys[0]) + MODE_STEPS[modes[0]]) % 12, modes[0]

    def fits(self, tags: str) -> bool:
        """Готовый трек с тегами заказа ``tags`` звучит, как просили: темп ± :data:`NEAR_BPM`, ноты той же гаммы. О
        названном теги молчат — не подходит."""
        made = sound_ask(tags) if self else SoundAsk()
        tempo = self.bpm is None or (made.bpm is not None and abs(made.bpm - self.bpm) <= NEAR_BPM)
        return tempo and (not self.keys or _parent(self.keys[0]) in [_parent(key) for key in made.keys])


def _parent(key: Key) -> int:
    """Тоника мажора на тех же нотах: у E phrygian и A minor — C."""
    return (key[0] - MODE_STEPS[key[1]]) % 12


def named_bpm(text: str) -> Optional[float]:
    """Темп из текста, даже вне :data:`knowledge.BPM_RANGE` (об этом говорят человеку): число у «BPM» или «ударов в
    минуту», отрезок «120–130» — середина. Число перед единицей важнее числа после («BPM: 83/4 = ~124.5 BPM»). После
    слова «темп» — только похожее на темп. Не назван — ``None``."""
    found = _tempos(text)
    return _middle(found[0]) if found else None


def _tempos(text: str) -> List["re.Match[str]"]:
    """Места текста, где назван темп, — первое и решает."""
    text = _SPOKEN_RUN.sub(_figures, text or "")
    found = [*_TEMPO_BEFORE_UNIT.finditer(text), *_TEMPO_AFTER_UNIT.finditer(text)]
    low, high = kn.BPM_RANGE
    return found or [match for match in _TEMPO_WORD.finditer(text) if low <= _middle(match) <= high]


def _figures(run: "re.Match[str]") -> str:
    """Числа словами — цифрами: «сто тридцать два» → «132», «сто двадцать сто тридцать» → отрезок «120-130», «десять сто
    сорок» → «10 140»; длина куска та же, чтобы места в тексте не сдвигались."""
    numbers: List[int] = []
    low = 0  # меньше этого — следующая часть того же числа
    for word in re.split("[ -]", run.group().lower().replace("ё", "е")):
        value = _SPOKEN[word]
        if value < low:
            numbers[-1] += value
        else:
            numbers.append(value)
        low = 100 if value >= 100 else 10 if value >= 20 else 0
    joint = "-" if min(numbers) >= kn.BPM_RANGE[0] else " "
    return joint.join(map(str, numbers)).ljust(len(run.group()))


def _middle(found: "re.Match[str]") -> float:
    ends = [float(end.replace(",", ".")) for end in found.groups() if end]
    return sum(ends) / len(ends)


def named_keys(text: str) -> Tuple[Key, ...]:
    """Тональности текста по порядку, без повторов: «C Major / E Phrygian», «си-бемоль минор», «key: F#m»."""
    found: Dict[int, Key] = {}
    text = text or ""
    for match in [*_KEY_LATIN.finditer(text), *_KEY_RUSSIAN.finditer(text)]:
        note, sign, mode = match.groups()
        found[match.start(1)] = (_tonic(note, sign), _MODE_WORDS[mode.lower()])
    for match in _KEY_SHORT.finditer(text):
        note, sign, minor = match.groups()
        found[match.start(1)] = (_tonic(note, sign), "minor" if minor else "major")
    ordered: List[Key] = [found[start] for start in sorted(found)]
    return tuple(dict.fromkeys(ordered))


def _tonic(note: str, sign: Optional[str]) -> int:
    root = kn.KEY_NOTE_WORDS[note.lower()] if note.lower() in kn.KEY_NOTE_WORDS else kn.ROOTS.index(note.upper())
    return (root + _SIGNS.get((sign or "").strip(" -").lower(), 0)) % 12


def sound_ask(text: str) -> SoundAsk:
    """Темп и тональности из слов человека; темп вне :data:`knowledge.BPM_RANGE` не берётся, дробный округляется."""
    bpm, (low, high) = named_bpm(text), kn.BPM_RANGE
    whole = None if bpm is None else int(bpm + 0.5)
    return SoundAsk(whole if whole is not None and low <= whole <= high else None, named_keys(text))


def blank_sound(text: str) -> str:
    """Текст без слов о темпе и тональности, на их месте пробелы той же длины: «сет про космос 125 BPM» — сет про
    космос, а не «про космос 125 BPM». Не названо ни то ни другое — текст как есть."""
    text = text or ""
    found = [*_tempos(text), *_KEY_LATIN.finditer(text), *_KEY_RUSSIAN.finditer(text), *_KEY_SHORT.finditer(text)]
    for match in [*found, *_SOUND_WORD.finditer(text)] if found else ():
        text = text[:match.start()] + " " * (match.end() - match.start()) + text[match.end():]
    return text


__all__ = ["Key", "MODE_STEPS", "NEAR_BPM", "SoundAsk", "blank_sound", "named_bpm", "named_keys", "sound_ask"]
