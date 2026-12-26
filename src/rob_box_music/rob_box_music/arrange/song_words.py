"""Слова новой песни хора (rob_box_project#5542): просьба к модели, разбор ответа, проверка размера, рифмы, ударений.

Модель пишет песню за несколько секунд, если не рассуждает, но сбивается: то строка длиннее, то ударение подогнано под
размер («Пе́тух», «Барси́к»). Поэтому песен просят несколько разом и в двух размерах, размер и рифму считает код, а
ударения слов — отдельный вопрос модели, уже без размера; понятную и по делу выбирает редактор. Всё вместе —
:func:`write_song`; модель спрашивает робот.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .new_song import SongText
from .verse import STRESS_MARK, WEAK_WORDS

#: Песен за одну просьбу: без сбоев выходит каждая восьмая, а ждать их разом почти не дольше, чем одну.
SONG_COPIES = 16
#: Строк в куплете и в припеве.
LINES = 4
MOODS, PACES = ("major", "minor"), ("slow", "medium", "fast")
#: Из готового текста в песню — столько знаков: в неё входит двенадцать строк.
GIVEN_CHARS = 2000
SECTIONS = ("verse", "chorus", "second")

_POET = """\
Ты — поэт-песенник. Человек просит робота сочинить песню и спеть её хором. Напиши слова: солист ведёт куплет, в \
припеве вступает весь хор.
Песня о том, что просил человек: повод, имена и подробности из просьбы звучат в словах. Просил пригласить — это \
приглашение, поздравить — поздравление, колыбельная — колыбельная. Темы нет — придумай свою, живую и неожиданную.
Пиши картинками и действием, как рассказ: кто пришёл, что сделал, что вышло. Второй куплет — следующая сцена. Припев — \
призыв или главная мысль, его подхватывают с первого раза. Без общих слов про счастье, мечту и мир. Каждая строка — \
законченная понятная фраза обычными словами в правильном порядке.
Ровно четыре строки в каждом куске. Размер строгий, во всей песне один: %s Рифма точная: %s; слово само с собой не \
рифмуется. Не ломай ударение ради размера: слово не ложится — возьми другое.
В каждом слове длиннее слога поставь знак ударения (U+0301) сразу после ударной гласной; букву ё пиши всегда, знак над \
ней не нужен. Только русские буквы: числа и чужие названия — словами, как их произносят. Без ремарок и скобок. Крепкое \
слово — только если его сказал сам человек.
mood: major — весёлая, праздничная; minor — грустная, грозная, таинственная. pace: slow — колыбельная и лирика, \
medium — обычная песня, fast — плясовая.
Пример на просьбу «сочини песню про %s»:
%s
Из примера бери только размер и рифму, не слова. Ответ — такой же JSON."""


@dataclass(frozen=True)
class Foot:
    """Размер песни: через сколько слогов ударение, сколько слогов в каждой строке, какие строки рифмуются."""

    step: int
    syllables: Tuple[int, ...]
    rhymes: Tuple[Tuple[int, int], ...]
    system: str


#: «Наш авто́бус в семь утра́»: ударение через слог, рифма парами.
TROCHEE = Foot(2, (7, 7, 7, 7), ((0, 1), (2, 3)), _POET % (
    "в строке 7 слогов, ударные — на нечётных местах, седьмой слог всегда ударный.",
    "первая строка со второй, третья с четвёртой", "утренний автобус", """\
{"title":"Утренний автобус","mood":"major","pace":"medium",
"verse":["Наш авто́бус в семь утра́","Е́дет ме́дленно с двора́,","Все зева́ют у окна́:","Ночь была́ совсе́м без сна."],
"chorus":["Эй, шофёр, дава́й вперёд,","Пусть авто́бус весь поёт!",
"Кто просну́лся — подпева́й,","Остано́вку не зева́й!"],
"second":["Ба́бушка с коро́бкой роз","Рассмеши́ла нас до слёз:",
"Вме́сто ска́зок и газе́т","Раздала́ нам сто конфе́т."]}"""))
#: «До́брое у́тро, сосе́ди»: ударение через два слога — в первый размер такие слова не ложатся; рифма через строку.
DACTYL = Foot(3, (8, 7, 8, 7), ((0, 2), (1, 3)), _POET % (
    "в первой и третьей строке 8 слогов, во второй и четвёртой 7; ударные — ровно три: первый, четвёртый и седьмой "
    "слог, как в «До́брое у́тро, сосе́ди».",
    "первая строка с третьей, вторая с четвёртой", "снег во дворе", """\
{"title":"Снег во дворе","mood":"major","pace":"medium",
"verse":["Но́чью мело́ и шуме́ло,","У́тром засы́пан поро́г.","Дво́рник берётся за де́ло —","Сне́гом наби́лся сапо́г."],
"chorus":["Эй, помоги́те сосе́дям:","Сне́га на всех намело́!",
"Вы́лепим ба́бу с медве́дем —","Ста́нет и в сту́жу тепло́!"],
"second":["Ба́ба стои́т на парко́вке,","Ша́пку сосе́дка дала́.",
"Нос ей нашли́ из морко́вки —","Ча́ем зако́нчим дела́!"]}"""))
FEET = (TROCHEE, DACTYL)

STRESS_SYSTEM = """\
Поставь ударения в русских словах, как их произносят в обычной речи. Знак — U+0301 сразу после ударной гласной: \
«звони́т», «ба́рсик», «то́рты». Слово произносят по-разному в разных значениях — дай все варианты через «/»: \
«за́мок/замо́к». Верни те же слова в том же порядке. Ответ — JSON {"words":["…"]}."""

EDITOR_SYSTEM = """\
Ты — редактор песен. Человек попросил робота сочинить песню, поэты прислали варианты. Расставь их от лучшего к \
худшему. Лучший — о том, что просили, понятный на слух с первого раза, складный, с живыми картинками и запоминающимся \
припевом. Бессмыслица, оборванные фразы, слова ради рифмы и неверный порядок слов хуже всего. \
Ответ — JSON {"order":[номера]}."""

_LINES_SCHEMA = {"type": "array", "items": {"type": "string"}, "minItems": LINES, "maxItems": LINES}
SONG_SCHEMA: Mapping[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["title", "mood", "pace", *SECTIONS],
    "properties": {
        "title": {"type": "string", "maxLength": 40}, "mood": {"type": "string", "enum": list(MOODS)},
        "pace": {"type": "string", "enum": list(PACES)}, **{section: _LINES_SCHEMA for section in SECTIONS}}}
STRESS_SCHEMA: Mapping[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["words"],
    "properties": {"words": {"type": "array", "items": {"type": "string"}}}}
EDITOR_SCHEMA: Mapping[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["order"],
    "properties": {"order": {"type": "array", "items": {"type": "integer"}}}}


@dataclass(frozen=True)
class Ask:
    """Просьба к модели; ``temperature`` — сколько выдумки: поэтам — чтобы песни вышли разные, остальным — ноль."""

    system: str
    user: str
    schema: Mapping[str, Any]
    temperature: float = 0.0


#: Ответы модели на просьбы, заданные разом; ``None`` — на эту не ответила.
AskAll = Callable[[Sequence[Ask]], Sequence[Optional[Mapping[str, Any]]]]

VOWELS = "аеёиоуыэюя"
#: Латинские буквы, которые модель путает с русскими: в песне все буквы русские.
_TWINS = str.maketrans("aeopcyxkmtbhuABCEHKMOPTXY", "аеорсухкмтвниАВСЕНКМОРТХУ")
#: Знаки, которыми модель помечает ударение вместо U+0301.
_MARKS = str.maketrans({mark: STRESS_MARK for mark in "\u02b9\u00b4\u02ca\u0300\u2019'`"})
_WORD = re.compile(rf"[а-яё][а-яё{STRESS_MARK}]*", re.IGNORECASE)

#: Цена сбоя: слог лишний или потерян, ударение не на своём месте, ударение неизвестно, конец строки не по размеру.
_LENGTH, _MISPLACED, _UNKNOWN, _SOFT_END = 2.0, 2.0, 0.5, 1.5
_BETWEEN = 1.0  # ударное слово целиком между сильными местами: «снег бе́лый па́дает»
#: Цена рифмы: близкой и никакой; за каждое место ниже первого у редактора.
_NEAR_RHYME, _NO_RHYME, _BEHIND = 1.0, 3.0, 1.0


@dataclass(frozen=True)
class _Word:
    """Слово строки: буквы без знаков и номер ударной гласной; ``None`` — ударение неизвестно."""

    letters: str
    stress: Optional[int]

    @classmethod
    def of(cls, text: str) -> "_Word":
        """Знак ударения считается только один и только на гласной; «ё» ударная сама."""
        letters, marks, yo = "", [], []
        for letter in text:
            count = _vowels(letters)
            if letter == STRESS_MARK:
                marks += [count - 1] if letters and letters[-1].lower() in VOWELS else []
                continue
            yo += [count] if letter in "ёЁ" else []
            letters += letter
        if _vowels(letters) < 2:
            return cls(letters, 0 if _vowels(letters) else None)
        return cls(letters, yo[-1] if yo else marks[0] if len(set(marks)) == 1 else None)

    @property
    def vowels(self) -> int:
        return _vowels(self.letters)

    @property
    def spots(self) -> List[int]:
        return [spot for spot, letter in enumerate(self.letters.lower()) if letter in VOWELS]

    @property
    def marked(self) -> str:
        """Слово со знаком ударения, если он нужен."""
        if self.vowels < 2 or self.stress is None or self.letters[self.spots[self.stress]] in "ёЁ":
            return self.letters
        after = self.spots[self.stress] + 1
        return self.letters[:after] + STRESS_MARK + self.letters[after:]


def _vowels(letters: str) -> int:
    return sum(letter in VOWELS for letter in letters.lower())


def clean_line(line: Any) -> str:
    """Строка для движка: русские буквы, знаки препинания и U+0301 там, где он нужен."""
    text = unicodedata.normalize("NFD", str(line).translate(_MARKS)).translate(_TWINS)
    text = _WORD.sub(lambda found: _Word.of(found.group()).marked, unicodedata.normalize("NFC", text))
    text = re.sub(rf"(?<![{VOWELS}{VOWELS.upper()}]){STRESS_MARK}", "", text)
    text = " ".join(re.sub(rf"[^а-яё{STRESS_MARK} ,.!?]+", " ", text, flags=re.IGNORECASE).split())
    return re.sub(r" (?=[,.!?])", "", text)


def _words(line: str) -> List[_Word]:
    return [_Word.of(word) for word in _WORD.findall(line)]


def song_request(said: str, topic: str = "", foot: Foot = TROCHEE, given: str = "") -> Ask:
    """Просьба о песне: фраза человека целиком и тема, если код её расслышал. ``given`` — текст, из которого песня:
    робот его только что читал."""
    heard = f"Просьба человека (распознана с голоса, слова могли исказиться): «{said.strip()}»."
    return Ask(foot.system, heard + (f" Тема песни: {topic}." if topic else "") + _given(given), SONG_SCHEMA,
               temperature=1.0)


def _given(text: str) -> str:
    """Готовый текст в просьбе: песня — он же, а не другая на его тему."""
    return "" if not text.strip() else (
        "\nПесня — вот этот рассказ, робот только что его читал. Переложи его, а не сочиняй другой: те же герои, "
        "события и шутки по порядку, а слова — в размере и с рифмой. Не влезло всё — оставь главное.\n"
        f"«{text.strip()[:GIVEN_CHARS]}»")


def read_song(answer: Optional[Mapping[str, Any]]) -> Optional[SongText]:
    """Ответ модели → слова; ``None`` — не песня: куска нет или строк в нём не четыре."""
    parts: List[Tuple[str, ...]] = []
    for section in SECTIONS:
        lines = (answer or {}).get(section)
        parts.append(tuple(filter(None, map(clean_line, lines))) if isinstance(lines, list) else ())
    if answer is None or any(len(lines) != LINES for lines in parts):
        return None
    mood, pace = answer.get("mood"), answer.get("pace")
    title = clean_line(answer.get("title") or "").replace(STRESS_MARK, "").strip(" .,")
    return SongText(*parts, mood=mood if mood in MOODS else MOODS[0], pace=pace if pace in PACES else "medium",
                    title=title)


def song_cost(text: SongText) -> float:
    """Сколько в песне сбоев размера, рифмы и ударений; 0 — ни одного. Размер — тот, в который она ложится лучше."""
    return min(sum(_section_cost(lines, foot) for lines in (text.verse, text.chorus, text.second)) for foot in FEET)


def _section_cost(lines: Sequence[str], foot: Foot) -> float:
    return sum(line_cost(line, foot, number) for number, line in enumerate(lines)) + sum(
        rhyme_cost(lines[first], lines[second]) for first, second in foot.rhymes)


def line_cost(line: str, foot: Foot = TROCHEE, number: int = 0) -> float:
    """Сбои размера в строке: число слогов, места ударений и конец строки. Строка с затактом сдвинута на слог."""
    words, wanted = _words(line), foot.syllables[number]
    count = sum(word.vowels for word in words)
    off = min(_off_beat(words, foot.step, shift) + _MISPLACED * shift for shift in range(foot.step))
    unknown = sum(word.vowels > 1 and word.stress is None for word in words)
    tail = (wanted - 1) % foot.step  # безударных слогов после последнего ударного
    soft = bool(words) and words[-1].stress is not None and words[-1].stress != words[-1].vowels - 1 - tail
    return _LENGTH * abs(count - wanted) + off + _UNKNOWN * unknown + _SOFT_END * soft


def _off_beat(words: Sequence[_Word], step: int, shift: int) -> float:
    """Ударения мимо своих мест: сильное место на безударном слоге — сбой, слово целиком между ними — терпимо."""
    cost, at = 0.0, 0
    for word in words:
        if word.vowels > 1 and word.stress is not None and (at + word.stress) % step != shift:
            strong = any(spot % step == shift for spot in range(at, at + word.vowels))
            weak = word.letters.lower() in WEAK_WORDS
            cost += _MISPLACED if strong else 0.0 if weak else _BETWEEN
        at += word.vowels
    return cost


def rhyme_cost(first: str, second: str) -> float:
    """Рифма на слух: точная — 0, близкая — 1, никакой или слово с самим собой — 3."""
    ends = [words[-1] for words in map(_words, (first, second)) if words]
    if len(ends) < 2 or ends[0].letters.lower() == ends[1].letters.lower():
        return _NO_RHYME
    (support, vowel, rest), (other_support, other_vowel, other_rest) = map(_ending, ends)
    if vowel != other_vowel:
        return _NO_RHYME
    if rest == other_rest:
        return 0.0 if rest or support == other_support else _NEAR_RHYME
    return _NEAR_RHYME if SequenceMatcher(None, rest, other_rest).ratio() >= 0.5 else _NO_RHYME


#: Как звучат ударные и безударные гласные, парные согласные на конце слова.
_STRESSED, _WEAK = str.maketrans("яёюиэ", "аоуые"), str.maketrans("ояеыэю", "аииииу")
_DEAF = str.maketrans("бвгджз", "пфктшс")


def _ending(word: _Word) -> Tuple[str, str, str]:
    """Конец слова на слух: согласная перед ударной гласной, сама гласная, всё после неё."""
    letters = re.sub(r"ть?ся$", "ца", word.letters.lower())
    letters = re.sub(r"(?<=[ео])го$", "во", letters)
    spots = [spot for spot, letter in enumerate(letters) if letter in VOWELS]
    if not spots:
        return "", "", letters
    at = spots[-1 if word.stress is None else min(word.stress, len(spots) - 1)]
    support = letters[:at].rstrip("ьъ")[-1:]
    rest = re.sub("[ьъ]", "", letters[at + 1:]).translate(_WEAK)
    last = max((spot for spot, letter in enumerate(rest) if letter in "аиу"), default=-1) + 1
    return support, letters[at].translate(_STRESSED), rest[:last] + rest[last:].translate(_DEAF)


def stress_request(text: SongText) -> Ask:
    """Вопрос об ударениях: слова без знаков и без строк — размер не подсказывает."""
    words = [word.letters.lower() for line in text.lines for word in _words(line) if word.vowels > 1]
    asked = [word for word in dict.fromkeys(words) if "ё" not in word]
    return Ask(STRESS_SYSTEM, json.dumps({"words": asked}, ensure_ascii=False), STRESS_SCHEMA)


def stressed(text: SongText, answer: Optional[Mapping[str, Any]]) -> SongText:
    """Песня с ударениями из ответа; слово с двумя верными ударениями остаётся как у поэта."""
    known: Dict[str, List[int]] = {}
    for item in (answer or {}).get("words") or ():
        for word in _words(clean_line(str(item).replace("/", " "))):
            if word.vowels > 1 and word.stress is not None:
                known.setdefault(word.letters.lower(), []).append(word.stress)

    def fixed(found: "re.Match[str]") -> str:
        word = _Word.of(found.group())
        stresses = known.get(word.letters.lower(), [word.stress])
        return replace(word, stress=word.stress if word.stress in stresses else stresses[0]).marked

    verse, chorus, second = (tuple(_WORD.sub(fixed, line) for line in lines)
                             for lines in (text.verse, text.chorus, text.second))
    return replace(text, verse=verse, chorus=chorus, second=second)


def editor_request(said: str, songs: Sequence[SongText], given: str = "") -> Ask:
    """Вопрос редактору: какая из песен лучше отвечает просьбе; из готового текста ``given`` — какая ближе к нему."""
    texts = [f"{number}. «{song.title}»\n" + "\n".join((*song.verse, *song.chorus, *song.second))
             for number, song in enumerate(songs, 1)]
    asked = f"Просьба: «{said.strip()}».{_given(given)}\n\n" + "\n\n".join(texts).replace(STRESS_MARK, "")
    return Ask(EDITOR_SYSTEM, asked, EDITOR_SCHEMA)


def write_song(ask: AskAll, said: str, topic: str = "", given: str = "") -> Optional[SongText]:
    """Песня по просьбе: поэты разом, потом ударения и редактор разом. ``given`` — готовый текст, который надо спеть.
    ``None`` — модель не ответила ни одной песней."""
    poets = [song_request(said, topic, FEET[number % len(FEET)], given) for number in range(SONG_COPIES)]
    songs = [song for song in map(read_song, ask(poets)) if song]
    if not songs:
        return None
    answers = ask([*map(stress_request, songs), editor_request(said, songs, given)])
    songs = [stressed(song, answer) for song, answer in zip(songs, answers)]
    order = [number for number in (answers[-1] or {}).get("order") or () if isinstance(number, int)]
    costs = [song_cost(song) + _BEHIND * (order.index(number) if number in order else len(songs))
             for number, song in enumerate(songs, 1)]
    return songs[costs.index(min(costs))]


__all__ = ["Ask", "DACTYL", "FEET", "SONG_COPIES", "TROCHEE", "clean_line", "read_song", "rhyme_cost", "song_cost",
           "stressed", "write_song"]
