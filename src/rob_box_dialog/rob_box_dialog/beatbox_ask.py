"""Битбокс словами человека (rob_box_project#5542): номер, подложка под чтение робота или бит для самого человека.

Просят ли битбокс вообще, решает :func:`rob_box_dialog.knowledge.beatbox_asked`. Здесь — чего от него хотят:

* «зачитай рэп под битбокс», «спой с битбоксом» — читает робот, битбокс — его подложка (:func:`over_beatbox`,
  :func:`performs_over_beatbox`);
* «сделай битбокс, я зачитаю», «битбокс под мой рэп» — читает человек, от робота нужен бит (:func:`beat_for_reader`);
* «битбокс и включи мигалку» — рядом другая просьба, один заказ её не исполнит (:func:`more_than_beatbox`).

Слова — таблицами, без модели и регулярок (ADR-0148).
"""

from __future__ import annotations

from typing import FrozenSet, List, Mapping, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.second_ask import ASK_JOINS
from rob_box_dialog.tools_view import motion_named, requested_groups
from rob_box_dialog.words import name_tokens

#: Предлог подложки → форма слова при нём: «под битбокс», «с битбоксом».
UNDER_FORMS: Mapping[str, Tuple[str, ...]] = {"под": ("битбокс",), "с": ("битбоксом",), "со": ("битбоксом",)}
#: Слова между предлогом и «битбокс»: «под свой битбокс», «под твой кайфовый битбокс».
OWN_WORDS: FrozenSet[str] = frozenset(("свой", "твой", "мой", "наш", "этот", "такой", "какой-нибудь", "свои", "твои"))
#: Человек читает сам: «я зачитаю», «мы споем», «буду читать».
READER_VERBS: FrozenSet[str] = frozenset((
    "зачитаю", "почитаю", "прочитаю", "прочту", "зачту", "читаю", "спою", "пою", "буду", "начну", "попробую",
    "зачитаем", "почитаем", "читаем", "споем", "поем", "будем", "начнем"))
READER_WHO: FrozenSet[str] = frozenset(("я", "мы"))
#: «Битбокс под мой рэп», «под нашу песню», «под рэп»: читают люди, а битбокс — для них.
READER_OWN: FrozenSet[str] = frozenset(("мой", "мою", "мое", "мои", "наш", "нашу", "наше", "наши"))
READ_PIECES: FrozenSet[str] = frozenset(("рэп", "рэпчик", "рэпчину", "песню", "песенку", "куплет", "стих", "фристайл"))
#: Чтение, которое не рэп и не песня: вид выступления выбирает модель, форма хода его не сужает.
TOLD_STEMS: Tuple[str, ...] = ("стих", "сказк", "анекдот", "истори", "басн", "поэм", "новост", "шутк")
#: Группы тулов, слова которых заказ битбокса исполняет сам: музыка и звуки («бит», «битбокс»), громкость («…и
#: погромче»).
BEATBOX_GROUPS: FrozenSet[str] = frozenset(("music", "sound", "volume"))
#: «…и пришли сюда файл»: запись присылает тот же заказ.
FILE_GROUP = "song_file"
#: Глаголы второй просьбы. «Давай», «ещё», «хочу» просьбой сами не бывают.
SECOND_VERBS: FrozenSet[str] = frozenset((*kn.BEATBOX_ASK_VERBS, *kn.SPEECH_ASK_VERBS)) - frozenset((
    "давай", "давайте", "дай", "дайте", "еще", "хочу", "хотим", "хочется", "можешь", "сможешь", "умеешь", "надо",
    "нужно", "нужен", "жду", "ждем", "жги", "качни"))


def _under_spots(tokens: Sequence[str]) -> Tuple[int, ...]:
    """Места предлогов, при которых «битбокс» — подложка."""
    out = []
    for spot, token in enumerate(tokens):
        if token not in kn.BEATBOX_OBJECT_FORMS:
            continue
        at = spot - 1
        while at >= 0 and (tokens[at] in OWN_WORDS or tokens[at].endswith(kn.INTRO_ADJECTIVE_ENDINGS)):
            at -= 1
        if at >= 0 and token in UNDER_FORMS.get(tokens[at], ()):
            out.append(at)
    return tuple(out)


def over_beatbox(text: str) -> bool:
    """Битбоксом просят подложку, а не номер: «зачитай рэп под битбокс», «спой под свой битбокс», «рэп с битбоксом»."""
    return bool(_under_spots(name_tokens(text or "")))


def beat_for_reader(text: str) -> bool:
    """Читает или поёт сам человек, а робот держит бит: «сделай битбокс, я зачитаю рэп», «побитбоксь под мою песню»,
    «битбокс под рэп». «Зачитай рэп под битбокс» — нет: там читает робот."""
    tokens = name_tokens(text or "")
    boxed = any(token in kn.BEATBOX_OBJECT_FORMS + kn.BEATBOX_VERB_FORMS for token in tokens)
    if not boxed or set(tokens) & set(kn.BEATBOX_REFUSALS):
        return False
    if set(tokens) & READER_WHO and set(tokens) & READER_VERBS:
        return True
    after = [tokens[at + 1:at + 3] for at, token in enumerate(tokens) if token == "под"]
    return any(set(words[:1]) & (READER_OWN | READ_PIECES) for words in after)


def performs_over_beatbox(text: str) -> bool:
    """Робота просят читать или петь под битбокс, хотя хост пути пения этого не узнал: «давай рэп под битбокс»,
    «зачитай под битбокс». Стих, сказка и анекдот — нет: их вид выбирает модель (:data:`TOLD_STEMS`)."""
    tokens = name_tokens(text or "")
    spots = _under_spots(tokens)
    if not spots or beat_for_reader(text) or set(tokens) & (set(kn.BEATBOX_REFUSALS) | set(kn.QUESTION_LEADS)):
        return False
    if any(token.startswith(TOLD_STEMS) for token in tokens):
        return False
    return bool(set(tokens) & set(kn.BEATBOX_ASK_VERBS)) or any(map(kn.imperative_verb, tokens[:2]))


def more_than_beatbox(text: str) -> bool:
    """Рядом с битбоксом, через союз, просят другое: движение («…и поезжай на кухню»), тулы чужой группы, второй глагол
    просьбы («…и расскажи анекдот», «включи мигалку и сделай битбокс»)."""
    boxed = set(kn.BEATBOX_OBJECT_FORMS + kn.BEATBOX_VERB_FORMS)
    return any(_another_ask(words) for words in _parts(name_tokens(text or "")) if not boxed & set(words))


def _parts(tokens: Sequence[str]) -> List[List[str]]:
    """Слова реплики кусками между союзами."""
    parts: List[List[str]] = [[]]
    for token in tokens:
        if token in ASK_JOINS:
            parts.append([])
        else:
            parts[-1].append(token)
    return parts


def _another_ask(words: Sequence[str]) -> bool:
    """Кусок реплики без битбокса — просьба о другом, а не о файле с записью и не обещание человека читать."""
    said = " ".join(words)
    groups = set(requested_groups(said))
    if FILE_GROUP in groups:
        return False
    return motion_named(said) or bool(groups - BEATBOX_GROUPS or set(words) & SECOND_VERBS)


__all__ = ["beat_for_reader", "more_than_beatbox", "over_beatbox", "performs_over_beatbox"]
