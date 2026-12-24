"""Обращение не тем именем - чужим или кличкой (ADR-0148: решает код, не промпт).

Биометрия сказала «собеседник неизвестен» (``name_state`` не ``confirmed``), а модель ответила «Понял, Саша.» - имя
из истории разговора, где до этого говорили Саша и Борис. Имя человеку даёт только подтверждённый профиль голоса
(``speaker_adapter.speaker_block``), поэтому обращение к нему по ЛЮБОМУ имени, кроме названного им самим в этой
реплике, - выдумка: ``VIOLATION_FOREIGN_NAME``. Кличка («Бородач в синем», ``about_only``) - только для рассказа О
человеке другим (ADR-0164 §4.1): обращение кличкой - то же нарушение, и к узнанному собеседнику тоже.

Знание о том, что считается обращением, живёт здесь одно (:func:`addressed`, :func:`without_address`); имена сверяются
по словам и падежам (``words.name_key``), а не подстрокой. Имя в речи О третьем лице («Саша просил передать…», «Это
сказал Борис.») - не обращение и не трогается: обращение - имя в начале фразы перед запятой или «!» («Саша, понял.»),
после запятой перед знаком конца («Понял, Саша.», «Привет, Борис, как дела?») или после слова-приветствия
(``ADDRESS_LEAD_WORDS``: «Привет Борис!»). Имена через запятую или «и» - один ряд, и место в фразе у него одно: «Саша,
Борис, привет!» - обращение к обоим, «Утром были Саша, Бородач в синем.» - рассказ об обоих.

Чего отсюда не видно: клички, сказанной не целиком («Привет, Бородач!»), и «Ты - Бородач в синем.» - по виду это
рассказ о человеке.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Collection, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

from rob_box_core.speaker_wire import NAME_CONFIRMED
from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Ask, Command
from rob_box_dialog.words import name_key, name_tokens

_WORD = re.compile(r"[\w-]+")
#: Конец обращения: запятая или знак конца фразы (тире и двоеточие делают имя подлежащим: «Борис - молодец»).
_END = ",.!?…;"
#: Конец фразы: после него следующее слово - начало предложения.
_SENTENCE_END = ".!?…"
#: Что стоит между именами одного ряда.
_ROW_LINKS = (",", "и", ", и")
#: Предел шагов вычистки: фраза не бесконечна, а цикл «найди - вырежи» обязан кончиться.
_STRIP_STEPS = 8


@dataclass(frozen=True)
class _Mention:
    """Имя или кличка в тексте: где (кличка в кавычках - вместе с ними) и как написано."""

    start: int
    end: int
    name: str
    #: Обращаться так нельзя; иначе - известное имя, важное только соседством в ряду.
    foreign: bool
    #: Именительный падеж: «Я сказал Саше, Борис.» - не ряд, а обращение к Борису.
    nominative: bool


@dataclass(frozen=True)
class _Address:
    """Обращение, в котором есть запрещённые имена ``names``: что вырезать и что из него оставить (``kept``)."""

    start: int
    end: int
    kept: str
    names: Tuple[str, ...]


def name_keys(names: Iterable[Any]) -> FrozenSet[str]:
    """Ключи имён для сверки (``words.name_key``: регистр, ё, падеж). Метка из нескольких слов («Иван Петров») - ключ
    каждого слова; метки «незнакомый голос», «голос без имени» и пустые - не имена."""
    keys = set()
    for name in names:
        label = str(name or "").strip()
        if not label or label.lower() in kn.SPEAKER_LABELS_NOT_NAMES:
            continue
        keys.update(key for key in map(name_key, name_tokens(label)) if key)
    return frozenset(keys)


def nickname_keys(nicknames: Iterable[str], said: Iterable[Any] = ()) -> FrozenSet[str]:
    """Ключи кличек - в том же наборе, что ключи имён (:func:`name_keys`), но сверяются строже: кличка бывает обычными
    словами. Кличка из нескольких слов - ключ с пробелами: она узнаётся только целиком («Любитель Вагнера» - это не
    «Вагнер»). Из одного - ключ с заглавной: «Философ» в тексте - кличка, «философ» - просто слово. Кличка, которая
    есть в словах ``said`` (реплика человека, его имя), - не выдумка робота: ключа у неё нет."""
    heard = tuple(map(_spaced, said))
    keys = set()
    for nickname in nicknames:
        words = name_tokens(nickname)
        if words and not any(_spaced(nickname) in text for text in heard):
            keys.add(" ".join(words) if len(words) > 1 else name_key(words[0]).capitalize())
    return frozenset(keys)


def _spaced(text: Any) -> str:
    """Слова текста ключами ``words.name_key`` через пробел и с пробелом по краям: слова подряд ищутся подстрокой."""
    return f" {' '.join(map(name_key, name_tokens(str(text or ''))))} "


def face_names(results: Iterable[Any]) -> Tuple[str, ...]:
    """Имена лиц из кадра, которые модель прочитала в исходах тулов хода (``data.faces[].name``,
    ``get_perception_context``). Лицо в кадре - не говорящий (#4388: «Вижу тебя… Литвин» неопознанному собеседнику,
    в кадре было фото «Литвин»): обращаться к неподтверждённому собеседнику этим именем - так же выдумка, как именем
    из истории разговора."""
    names = []
    for result in results:
        data = result.get("data") if isinstance(result, Mapping) else getattr(result, "data", None)
        faces = data.get("faces") if isinstance(data, Mapping) else None
        for face in faces if isinstance(faces, (list, tuple)) else ():
            name = face.get("name") if isinstance(face, Mapping) else None
            if name:
                names.append(str(name))
    return tuple(names)


def named(speaker: Any) -> bool:
    """Имя собеседника подтверждено профилем голоса: только тогда лицо в кадре может оказаться им. Снимка собеседника
    нет (``None``: фраза без биометрии - инъекция, первая после рестарта, Telegram) - не подтверждено: модель видит
    в снимке хода тот же ``name_state=unknown`` (``speaker_adapter.speaker_block``), и звать его именем лица из кадра -
    выдумка (#4388, живой 05.11 10:31: «Вижу тебя, Литвин…» после рестарта, ``speaker=None``)."""
    return speaker is not None and getattr(speaker, "name_state", None) == NAME_CONFIRMED


def unconfirmed(speaker: Any) -> bool:
    """Собеседник есть в снимке, а его имя не подтверждено: ему имени не дают (``None`` - снимка собеседника нет, как у
    канала без биометрии: о нём код ничего не утверждает)."""
    return speaker is not None and getattr(speaker, "name_state", None) != NAME_CONFIRMED


def _mentions(text: str, keys: Collection[str]) -> List[_Mention]:
    """Имена и клички текста по порядку; начиная с каждого слова - самая длинная подходящая кличка."""
    words = list(_WORD.finditer(text))
    sizes = sorted({1, *(len(key.split()) for key in keys)}, reverse=True)
    found: List[_Mention] = []
    for index, word in enumerate(words):
        if found and word.start() < found[-1].end:
            continue  # слово уже найденной клички
        candidates = (_mention(text, words[index:index + size], keys) for size in sizes)
        mention = next((candidate for candidate in candidates if candidate is not None), None)
        if mention is not None:
            found.append(mention)
    return found


def _mention(text: str, words: Sequence["re.Match[str]"], keys: Collection[str]) -> Optional[_Mention]:
    """Имя или кличка из этих слов подряд, или ``None``. Имя вне ``keys`` - только из словаря и с заглавной."""
    start, end = words[0].start(), words[-1].end()
    name = text[start:end]
    folded = " ".join(name.lower().replace("ё", "е").split())
    if len(words) > 1:
        return _Mention(*_quoted(text, start, end), name, True, True) if folded in keys else None
    key, capital = name_key(name), name[0].isupper()
    if capital and key.capitalize() in keys:
        return _Mention(*_quoted(text, start, end), name, True, folded == key)
    if key in keys or (capital and key in kn.KNOWN_FIRST_NAMES):
        return _Mention(start, end, name, key in keys, folded == key)
    return None


def _quoted(text: str, start: int, end: int) -> Tuple[int, int]:
    """Границы клички вместе с кавычками вокруг неё, если они есть."""
    around = 0 < start and end < len(text) and kn.QUOTE_PAIRS.get(text[start - 1]) == text[end]
    return (start - 1, end + 1) if around else (start, end)


def _rows(text: str, keys: Collection[str]) -> List[List[_Mention]]:
    """Ряды имён: соседние - через запятую или «и» и в одном падеже; имя без соседей - ряд из одного."""
    rows: List[List[_Mention]] = []
    for mention in _mentions(text, keys):
        last = rows[-1][-1] if rows else None
        between = " ".join(text[last.end:mention.start].lower().split()) if last is not None else ""
        if last is not None and between in _ROW_LINKS and last.nominative == mention.nominative:
            rows[-1].append(mention)
        else:
            rows.append([mention])
    return rows


def _ends(text: str, end: int) -> bool:
    """После ``end`` - знак конца обращения или конец текста."""
    return text[end:].lstrip()[:1] in ("", *_END)


def _bounds(text: str, start: int, end: int) -> Optional[Tuple[int, int]]:
    """Границы вырезки обращения, чьи имена стоят в ``start:end``, или ``None``: это рассказ о человеке, не обращение
    к нему."""
    if not _ends(text, end):
        return None
    before, after = text[:start].rstrip(), text[end:].lstrip()
    if before.endswith(","):  # «Понял, Саша.»: режем запятую вместе с именем
        return len(before) - 1, end
    lead = name_tokens(before)[-1:] if before and before[-1] not in _SENTENCE_END else ()
    if lead and lead[0] in kn.ADDRESS_LEAD_WORDS:  # «Привет Борис!»
        return len(before), end
    sentence_start = not before or before[-1] in _SENTENCE_END
    if sentence_start and after[:1] in (",", "!"):  # «Саша, понял.» - имя и знак за ним
        return start, len(text) - len(after) + 1
    return None


def _address(text: str, row: Sequence[_Mention]) -> Optional[_Address]:
    """Обращение, которое составляет ряд имён, или ``None``: рассказ или запрещённых имён в нём нет. За рядом идёт
    слово, а не знак, - ряд рассказа («Саша и Борис заходили»); только у пары через запятую последнее имя - уже
    следующая фраза («Саша, Борис просил передать…» - обращение к Саше)."""
    if len(row) == 2 and not _ends(text, row[-1].end):
        row = row[:1]
    names = tuple(mention.name for mention in row if mention.foreign)
    bounds = _bounds(text, row[0].start, row[-1].end) if names else None
    if bounds is None:
        return None
    kept = " и ".join(mention.name for mention in row if not mention.foreign)
    return _Address(row[0].start, row[-1].end, kept, names) if kept else _Address(*bounds, "", names)


def _addresses(text: str, keys: Collection[str]) -> List[_Address]:
    """Обращения с запрещёнными именами в порядке следования."""
    return [address for address in (_address(text, row) for row in _rows(text, keys)) if address is not None]


def addressed(text: Optional[str], keys: Collection[str]) -> Tuple[str, ...]:
    """Имена и клички из ``keys`` (:func:`name_keys`, :func:`nickname_keys`), которыми ``text`` обращается к
    собеседнику, как они написаны."""
    return tuple(name for address in _addresses(text or "", keys) for name in address.names)


def without_address(text: str, keys: Collection[str]) -> str:
    """``text`` без обращений по именам из ``keys``: «Понял, Саша.» → «Понял.», «Привет, Борис, как дела?» → «Привет,
    как дела?», «Саша, понял.» → «Понял.». Из ряда имён уходят только чужие. Фраза остаётся грамотной: пробелы и
    запятые подтянуты, первая буква предложения заглавная. Остались одни знаки - пусто."""
    for _step in range(_STRIP_STEPS):
        address = next(iter(_addresses(text, keys)), None)
        if address is None:
            break
        text = _joined(text[:address.start] + address.kept, text[address.end:])
    return text if any(c.isalnum() for c in text) else ""


def _joined(head: str, tail: str) -> str:
    """Две половины фразы после вырезки: знак конца встаёт к слову, начало предложения - с заглавной."""
    head, tail = head.rstrip(), tail.lstrip()
    if not tail:
        return head
    if tail[0] in _END:
        return head + tail
    if not head or head[-1] in _SENTENCE_END:
        tail = tail[:1].upper() + tail[1:]
    return f"{head} {tail}" if head else tail


def _clean(text: Optional[str], keys: Collection[str]) -> Optional[str]:
    return text if text is None else (without_address(text, keys) or None)


def spoken(cmd: Command) -> Tuple[str, ...]:
    """Слова модели, которые звучат человеку обращением: ``speech`` и вопрос ``ask`` (сегменты выступления - роли
    сказки, у них свои имена, не обращение)."""
    return tuple(t for t in (cmd.speech, cmd.ask.text if cmd.ask is not None else None) if t)


def offending(cmd: Command, keys: Collection[str]) -> Tuple[str, ...]:
    """Имена, которыми слова команды обращаются к собеседнику (пусто - нарушения нет)."""
    return tuple(name for text in spoken(cmd) for name in addressed(text, keys))


def unnamed(cmd: Command, keys: Collection[str]) -> Command:
    """Команда без обращений по именам в ``speech`` и ``ask.text``; остальное не тронуто. Речь, от которой ничего не
    осталось, - ``None`` (дальше решает ``words_owed``: ответ словами ждали); так же вопрос."""
    ask = cmd.ask
    if ask is not None and ask.text:
        text = _clean(ask.text, keys)
        ask = Ask(ask.expects, text, ask.key) if text else None
    return replace(cmd, speech=_clean(cmd.speech, keys), ask=ask)


__all__ = ["addressed", "face_names", "name_keys", "named", "nickname_keys", "offending", "spoken", "unconfirmed",
           "unnamed", "without_address"]
