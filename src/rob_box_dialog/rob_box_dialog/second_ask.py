"""Песня или крик зверя и другая просьба в одной реплике: разделить её на две (rob_box_project#5542).

«Робот, спой хором лэтэт сноу и поздравь всех с наступающим новым годом» (живой ход 24.12.2026 09:23:56Z): песню
заказывает код (:mod:`rob_box_dialog.code_order`), и вся реплика ушла в ``request_music``. Хор спел, поздравления не
было: заказ музыки слов не говорит, а модель код не звал.

Здесь реплика делится на просьбу спеть (сыграть) и просьбу сказать своими словами. Слова говорит модель, песню после
них заказывает код (``turn.words_then_song``) - в каком бы порядке их ни назвали: когда кончится песня, ход не знает.

Решают слова человека, без модели (ADR-0148), слова - :func:`rob_box_dialog.words.name_tokens`, новой регулярки нет.
Разбор узкий: граница между просьбами не ясна - просьба считается одной, и ход идёт как раньше.

Крик зверя короткий, и порядок у него человеческий (:func:`cry_and_rest`): «изобрази слона и расскажи анекдот» - крик,
потом анекдот; «поздравь Машу и порычи аллигатором» - слова, потом рык. Крик зовёт код, остальное - обычный ход.

:func:`asks_beside` отвечает проще: просят ли рядом с битбоксом или криком зверя ещё что-то.
"""

from __future__ import annotations

from typing import Collection, FrozenSet, List, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.choir_ask import CHOIR_HYPHEN_TAILS, CHOIR_SING_VERBS, choir_name
from rob_box_dialog.sung_piece import SUNG_PLAY_VERBS
from rob_box_dialog.tools_view import motion_named, requested_groups
from rob_box_dialog.words import name_tokens

#: Просят спеть или сыграть.
SONG_VERBS: FrozenSet[str] = frozenset(CHOIR_SING_VERBS) | SUNG_PLAY_VERBS
#: Просят сказать людям своё, и сам глагол говорит, что: «поздравь», «пожелай всем удачи».
GREET_VERBS: FrozenSet[str] = frozenset(
    (
        *("поздравь", "поздравьте", "поздравить", "пожелай", "пожелайте", "пожелать"),
        *("поприветствуй", "поприветствуйте", "поприветствовать", "приветствуй", "приветствуйте"),
        *("поздоровайся", "поздоровайтесь", "поздороваться", "попрощайся", "попрощайтесь", "попрощаться"),
        *("поблагодари", "поблагодарите", "поблагодарить", "извинись", "извинитесь", "извиниться"),
        *("представься", "представьтесь", "представиться", "пригласи", "пригласите", "пригласить"),
        *("подбодри", "подбодрите", "подбодрить", "похвали", "похвалите", "похвалить"),
    )
)
#: Просят сказать, но что - ещё надо назвать: «скажи тост», «расскажи, кто её написал». Голое «…и скажи» - не просьба.
TELL_VERBS: FrozenSet[str] = frozenset(
    (
        *kn.SPEECH_ASK_VERBS,
        *("передай", "передайте", "передать", "объяви", "объявите", "объявить"),
        *("напомни", "напомните", "напомнить"),
    )
)
#: Чем просьбы соединяют: «…и поздравь», «…а потом ещё скажи», «…после этого спой». Уходят из обеих частей.
ASK_JOINS: FrozenSet[str] = frozenset(
    ("и", "а", "да", "потом", "затем", "еще", "заодно", "также", "после", "этого", "тоже")
)
#: То же двумя словами: «…а в конце поздравь», «…после песни скажи», «…а как допоёшь, пожелай всем удачи».
JOIN_PAIRS: FrozenSet[Tuple[str, str]] = frozenset(
    (
        *(("в", "конце"), ("после", "песни"), ("после", "нее"), ("перед", "песней"), ("перед", "этим")),
        *((when, done) for when in ("когда", "как") for done in ("закончишь", "допоешь", "споешь", "сыграешь")),
    )
)
#: Просьба с условием: «если Маша там - поздравь её и спой», «…и когда она придёт, поздравь» - его проверяет модель.
CONDITIONS: FrozenSet[str] = frozenset(("если", "когда"))
#: Кому говорят: стоит и перед глаголом («…и всех поздравь»), а просьбы сказать без других слов не составляет.
TO_WHOM: FrozenSet[str] = frozenset(
    (
        *("всех", "всем", "нас", "нам", "меня", "мне", "его", "ему", "ее", "ей", "их", "им"),
        *("маму", "папу", "бабушку", "дедушку", "сестру", "брата", "гостей", "ребят", "друзей", "людей", "детей"),
        *("девушек", "девочек"),
    )
)
#: Как и кому петь - перед глаголом песни: «…а потом хором спой», «…и нам сыграй».
SONG_LEADS: FrozenSet[str] = frozenset(
    ("хором", "нам", "всем", "мне", "ему", "ей", "им", "ты", "вы", "сам", "сама", "пожалуйста")
)
#: Слова робота - длинное выступление: его с песней вместе собирает модель. «Перед песней поздравь всех» - не оно.
LONG_WORDS: Tuple[str, ...] = ("сказк", "истори", "рэп", "песн", "частушк", "поэм", "басн")
WHEN_WORDS: FrozenSet[str] = frozenset(("перед", "после"))
#: Слова просят внутри песни («спой песню и поздравь в ней Машу») или с условием после глагола («поздравь её, если
#: она там»).
NOT_BESIDE: FrozenSet[str] = frozenset(("ней", "нем", "песне", "если"))
#: Неопределённая форма без союза - не вторая просьба: «пригласи всех спеть хором», «спой хором поздравить маму».
INFINITIVE_ENDS: Tuple[str, ...] = ("ть", "ться")
SENTENCE_ENDS = ".!?;…"
#: Глаголы второй просьбы. «Давай», «ещё», «хочу» просьбой сами не бывают.
SECOND_VERBS: FrozenSet[str] = frozenset((*kn.BEATBOX_ASK_VERBS, *kn.SPEECH_ASK_VERBS)) - frozenset((
    "давай", "давайте", "дай", "дайте", "еще", "хочу", "хотим", "хочется", "можешь", "сможешь", "умеешь", "надо",
    "нужно", "нужен", "жду", "ждем", "жги", "качни"))
#: Глагол просьбы рядом с криком зверя: «…и расскажи анекдот», «…и поздравь Машу», «…и включи клубняк».
REQUEST_VERBS: FrozenSet[str] = SECOND_VERBS | GREET_VERBS | TELL_VERBS | SONG_VERBS
#: «…и пришли сюда файл»: запись присылает тот же заказ.
FILE_GROUP = "song_file"
#: Знаки, что остаются в конце песни от соединения: «спой катюшу, и поздравь всех».
JOIN_MARKS = " ,:—–-"


class SongAndWords(NamedTuple):
    """Две просьбы одной реплики, каждая словами человека: ``song`` - спеть или сыграть, ``words`` - сказать."""

    song: str
    words: str


class CryAndRest(NamedTuple):
    """Крик зверя и другая просьба, каждая словами человека; ``cry_first`` - в каком порядке просили."""

    cry: str
    rest: str
    cry_first: bool


class _Word(NamedTuple):
    """Слово реплики: как сказано, как сравнивать и кончается ли им предложение."""

    said: str
    key: str
    ends: bool


def song_and_words(text: str) -> Optional[SongAndWords]:
    """Песня и слова, о которых просит реплика; ``None`` - просьба одна, граница не ясна, слова просят внутри песни,
    у просьбы есть условие или рядом стоит поездка (её с остальным связывает вереница модели, ADR-0165)."""
    words = _words(text)
    keys = [word.key for word in words]
    song_at, words_at = _verb_at(keys, SONG_VERBS), _verb_at(keys, GREET_VERBS | TELL_VERBS)
    if song_at is None or words_at is None or motion_named(text):
        return None
    cut = _cut(words, song_at, words_at)
    if cut is None:
        return None
    first, second = words[:cut[0]], words[cut[1]:]
    song, own = (first, second) if song_at < words_at else (second, first)
    if not _only_words([word.key for word in own]) or _conditional(song) or _conditional(own):
        return None
    return SongAndWords(_said(song).rstrip(JOIN_MARKS), _said(own).rstrip(JOIN_MARKS))


def cry_and_rest(text: str) -> Optional[CryAndRest]:
    """Крик зверя и то, о чём просят кроме него; ``None`` - просьба одна, у крика есть условие, рядом поездка (её с
    остальным связывает вереница модели, ADR-0165) или непонятно, где граница. После крика годится любая просьба: она
    идёт обычным ходом. Перед криком - только слова (:func:`_only_words`): конца музыки и сказки крик ждал бы зря."""
    words = _words(text)
    if motion_named(text):
        return None
    for start in range(1, len(words)):
        end = _joins_from(words, start)
        joined = end < start or words[start - 1].ends
        if not end or words[start].key in ASK_JOINS or not (joined or words[start].key in REQUEST_VERBS):
            continue
        first, second = words[:end], words[start:]
        if _cry(first) and _request(second):
            return CryAndRest(_said(first).rstrip(JOIN_MARKS), _said(second), True)
        if joined and _cry(second) and _only_words([word.key for word in first]) and not _conditional(first):
            return CryAndRest(_said(second), _said(first).rstrip(JOIN_MARKS), False)
    return None


def _cry(part: Sequence[_Word]) -> bool:
    """Часть просит крик одного зверя (``knowledge.creature_asked``) и без условия."""
    return bool(kn.creature_asked(_said(part))) and not {word.key for word in part} & CONDITIONS


def _request(part: Sequence[_Word]) -> bool:
    """Часть начинается с просьбы: глагол - до первого союза («…и тюленя и расскажи анекдот» - ещё о зверях), а
    «скажи» знает, что."""
    keys = [word.key for word in part]
    clause = keys[:next((at for at, key in enumerate(keys) if key in ASK_JOINS), len(keys))]
    verb = _verb_at(clause, REQUEST_VERBS)
    if verb is None:
        return False
    return keys[verb] not in TELL_VERBS or bool(set(keys[verb + 1:]) - TO_WHOM - ASK_JOINS)


def asks_beside(text: str, about: Collection[str], own_groups: Collection[str]) -> bool:
    """Рядом с просьбой, через союз, просят другое: движение («…и поезжай на кухню»), тулы чужой группы, второй глагол
    («…и расскажи анекдот»). ``about`` - слова самой просьбы: кусок с ними не судится; ``own_groups`` - группы тулов,
    слова которых она исполняет сама."""
    parts: List[List[str]] = [[]]
    for token in name_tokens(text or ""):
        if token in ASK_JOINS:
            parts.append([])
        else:
            parts[-1].append(token)
    return any(_another_ask(words, own_groups) for words in parts if not set(about) & set(words))


def _another_ask(words: Sequence[str], own_groups: Collection[str]) -> bool:
    said = " ".join(words)
    groups = set(requested_groups(said))
    if FILE_GROUP in groups:
        return False
    return motion_named(said) or bool(groups - set(own_groups) or set(words) & SECOND_VERBS)


def _words(text: str) -> List[_Word]:
    """Слова реплики; частица через дефис в сравнение не идёт («спой-ка»), одинокие знаки - не слова."""
    found = []
    for said in (text or "").split():
        head, dash, tail = " ".join(name_tokens(said)).partition("-")
        if head:
            found.append(_Word(said, head if tail in CHOIR_HYPHEN_TAILS else head + dash + tail,
                               said[-1] in SENTENCE_ENDS))
    return found


def _said(words: Sequence[_Word]) -> str:
    return " ".join(word.said for word in words)


def _verb_at(keys: Sequence[str], verbs: Collection[str], start: int = 0) -> Optional[int]:
    """Место первого глагола из ``verbs``, начиная со ``start``; с отрицанием («не пой») - не просьба."""
    return next((at for at in range(start, len(keys)) if keys[at] in verbs and (not at or keys[at - 1] != "не")), None)


def _cut(words: Sequence[_Word], song_at: int, words_at: int) -> Optional[Tuple[int, int]]:
    """Где кончается первая просьба и где начинается вторая: перед одним из глаголов второй - союз или конец
    предложения. Распознаватель «и» теряет, поэтому без них хватает ясного глагола (:func:`_plain_cut`)."""
    keys = [word.key for word in words]
    song_first = song_at < words_at
    verbs, leads = (GREET_VERBS | TELL_VERBS, TO_WHOM) if song_first else (SONG_VERBS, SONG_LEADS)
    at: Optional[int] = max(song_at, words_at)
    while at is not None:
        start = at
        while start and keys[start - 1] in leads and not words[start - 1].ends:
            start -= 1
        end = _joins_from(words, start)
        joined = end < start or (start > 0 and words[start - 1].ends)
        if end and (joined or _plain_cut(keys, start, at, song_first)):
            return end, start
        at = _verb_at(keys, verbs, at + 1)
    return None


def _joins_from(words: Sequence[_Word], start: int) -> int:
    """Откуда идут слова, соединяющие просьбы, если вторая начинается со ``start``."""
    end = start
    while end and not words[end - 1].ends:
        pair = tuple(word.key for word in words[max(0, end - 2):end])
        if pair in JOIN_PAIRS:
            end -= 2
        elif words[end - 1].key in ASK_JOINS:
            end -= 1
        else:
            break
    return end


def _plain_cut(keys: Sequence[str], start: int, at: int, song_first: bool) -> bool:
    """Союза между просьбами нет: граница - ясный глагол слов в повелительной форме, а у песни есть название («спой
    пожелай мне удачи в бою» - название целиком); «поздравь всех спой хором …» - глагол пения."""
    if keys[at].endswith(INFINITIVE_ENDS) or set(keys[max(0, start - 2):start]) & ASK_JOINS:
        return False
    if song_first:
        return keys[at] in GREET_VERBS and bool(choir_name(" ".join(keys[:start])))
    return keys[at] in CHOIR_SING_VERBS and bool(set(keys[:start]) & GREET_VERBS)


def only_words(text: str) -> bool:
    """Реплика просит только сказать (:func:`_only_words`): «поздравь Машу», «расскажи анекдот»."""
    return _only_words([word.key for word in _words(text)])


def _only_words(keys: Sequence[str]) -> bool:
    """Часть просит только сказать: песни в ней нет, выступление не длинное, а «скажи» знает, что."""
    long_words = any(key.startswith(LONG_WORDS) and lead not in WHEN_WORDS for lead, key in zip(["", *keys], keys))
    if long_words or set(keys) & (SONG_VERBS | NOT_BESIDE):
        return False
    verb = _verb_at(keys, GREET_VERBS | TELL_VERBS)
    if verb is None:
        return False
    return keys[verb] in GREET_VERBS or bool(set(keys[verb + 1:]) - TO_WHOM - ASK_JOINS)


def _conditional(part: Sequence[_Word]) -> bool:
    """Просьба выполняется не всегда или не сейчас: условие стоит до её глагола или после союза. «Спой, если б я был
    султан» - название, «скажи, когда её написали» - вопрос."""
    keys = [word.key for word in part]
    verb = _verb_at(keys, SONG_VERBS | GREET_VERBS | TELL_VERBS) or 0
    return any(
        key in CONDITIONS and (at < verb or keys[at - 1] in ASK_JOINS or part[at - 1].ends)
        for at, key in enumerate(keys)
    )


__all__ = ["GREET_VERBS", "SONG_VERBS", "TELL_VERBS", "CryAndRest", "SongAndWords", "asks_beside", "cry_and_rest",
           "only_words", "song_and_words"]
