"""Просьба голосом Химеры (rob_box_project#5542): кого просят и о чём.

Химера — движок голоса, и люди зовут её исполнителем: «спой химерой калинку», «скажи голосом детской химеры привет»,
«химера, спой катюшу». Поёт ею хор, поэтому просьба спеть — его (:func:`rob_box_dialog.choir_ask.choir_asked`).
Остальное — рэп, слова, стих — она говорит сама: голос этой реплики ставит код (:func:`chimera_voice`), а голос робота
не меняется. Сказку она рассказывает на все свои голоса (:func:`chimera_tale`). «Спой про химеру» — тема, а не голос.

До 27.12.2026 форма хода требовала для таких просьб пения и речи от ``chimera_perform``. В поставке их нет, и робот
отвечал «Это Химера сейчас не умеет», хотя сам пел ею хором.

Слова — таблицами, без модели и регулярок (ADR-0148).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from rob_box_dialog import cast
from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens

#: Слово рядом с Химерой → её тело (:data:`rob_box_dialog.knowledge.CHIMERA_VOICES`); не названо — мужское.
BODY_STEMS: Mapping[str, Tuple[str, ...]] = MappingProxyType({
    "child": ("детск", "ребен", "мальчи", "девочк", "малыш"),
    "female": ("женск", "женщин", "девуш", "девич"),
    "male": ("мужск",),
})
#: Чем просят, если имя стоит в родительном: «голосом химеры», «голосами женской химеры», «хором химер».
VOICE_LEADS: FrozenSet[str] = frozenset(("голосом", "голосами", "тембром", "хором"))
#: Имя в творительном — исполнитель само по себе: «спой химерой».
PERFORMER_FORMS: FrozenSet[str] = frozenset(("химерой", "химерою"))
#: Так распознаватель пишет творительный падеж: 12.12.2026 «говори химерой детским» пришло как «говорит химеры детским».
#: Сразу за глаголом просьбы или словом «рэп» это одно и то же.
HEARD_AS: FrozenSet[str] = frozenset(("химеры", "химерам", "химера"))
#: Тело после имени: «химерой детской», «химерой женским голосом».
BODY_AFTER: FrozenSet[str] = frozenset(("детской", "детским", "женской", "женским", "мужской", "мужским", "голосом"))
#: Глаголы, которыми просят сказать или спеть. За ними имя с ошибкой в падеже — исполнитель, перед ними «химера» —
#: обращение.
ASK_VERBS: FrozenSet[str] = frozenset((
    *kn.SPEECH_ASK_VERBS, "спой", "спойте", "спеть", "пой", "пойте", "запой", "напой", "пропой", "исполни", "сыграй",
    "зачитать", "читай", "почитай", "поздоровайся", "поприветствуй", "поздравь", "представься"))
#: «Пусть химера споёт калинку» — то же, что «спой калинку химерой».
WISH_LEADS: FrozenSet[str] = frozenset(("пусть", "пускай"))
WISHED: Mapping[str, str] = MappingProxyType({
    "споет": "спой", "скажет": "скажи", "расскажет": "расскажи", "прочитает": "прочитай", "прочтет": "прочитай",
    "зачитает": "зачитай", "ответит": "ответь", "поздравит": "поздравь", "сыграет": "сыграй"})

#: Её тела героям сказки: голос каталога и его пол; детский тембр подходит герою любого пола.
ROLE_BODIES: Tuple[Tuple[str, str], ...] = tuple(
    (voice, kn.ROLE_VOICE_ANY_GENDER if body == "child" else body) for body, voice in kn.CHIMERA_VOICES.items())

Span = Tuple[int, int]


def chimera_spot(tokens: Sequence[str]) -> Optional[Span]:
    """Где в реплике слова о Химере-исполнителе: первое и следующее за последним; её не просят — ``None``."""
    return next((spot for at in range(len(tokens)) if (spot := _performer(tokens, at)) is not None), None)


def chimera_voice(text: str) -> str:
    """Голос каталога, которым просят сказать: «… химерой» — мужская Химера, «… детской химерой» — детская; Химеру не
    просят, спрашивают о ней или отказываются — пусто. «Говори химерой» — тоже пусто: это голос робота, а не реплики
    (``grammar._voice``)."""
    tokens = name_tokens(text or "")
    spot = chimera_spot(tokens)
    if spot is None or _not_asked(tokens, spot):
        return ""
    said = tokens[spot[0]:spot[1]]
    named = (body for body, stems in BODY_STEMS.items() if any(token.startswith(stems) for token in said))
    return kn.CHIMERA_VOICES[next(named, "male")]


def chimera_tale(perform: Any, narrator: str, editing: bool = False) -> Tuple[str, ...]:
    """Голоса сегментов сказки, которую просят рассказать Химерой: рассказывает она (``narrator``), герои — другие её
    тела, лишние — её же голосом. Живой робот 27.12.2026, 14:41 UTC, «расскажи химерой длинную сказку про енота»:
    рассказчиком был обычный голос, Химерой заговорил один енот. Правка идущей сказки (``editing``) героев не
    перекрашивает: их голоса уже решены."""
    pool = tuple(body for body in ROLE_BODIES if body[0] != narrator)
    heroes = None if editing else cast.segment_voices(perform.kind, perform.cast, perform.role_per_segment, pool)
    return cast.told_by(narrator, heroes or perform.voice_per_segment)


def without_chimera(text: str) -> str:
    """Реплика без слов о голосе Химеры: «спой химерой калинку» → «спой калинку», «пусть химера скажет привет» →
    «скажи привет». «Рэп химерой про химеру» тему сохраняет; просьбы нет — как сказано."""
    words = text.split()
    tokens = [_bare(word) for word in words]
    spot = chimera_spot(tokens)
    if spot is None:
        return text
    wished = bool(set(tokens[:spot[0] + 1]) & WISH_LEADS)
    rest = [*words[:spot[0]], *words[spot[1]:]]
    return " ".join(WISHED.get(_bare(word), word) if wished else word for word in rest)


def chimera_order(text: str) -> str:
    """Заказ для модели: голос Химеры из него вычеркнут. Его уже выбрал код (:func:`chimera_voice`), а модель принимала
    его за тему: «зачитай рэп химерой про кота» — «я зову его химерой — наполовину он» (набор №27, 26.12)."""
    return without_chimera(text) if chimera_voice(text) else text


def _performer(tokens: Sequence[str], at: int) -> Optional[Span]:
    """Химера на месте ``at`` — исполнитель; с ней уходят её тело, «голосом» и «пусть»."""
    if not tokens[at].startswith(kn.CHIMERA_STEM):
        return None
    first, last = _with_body(tokens, at)
    before = tokens[first - 1] if first else ""
    if before in VOICE_LEADS or before in WISH_LEADS:
        return first - 1, last
    after = tokens[last] if last < len(tokens) else ""
    return (first, last) if _called(tokens[at], before, after) else None


def _with_body(tokens: Sequence[str], at: int) -> Span:
    """Имя вместе с телом: «детской химерой», «химерой женским голосом»."""
    first, last = at, at + 1
    while first and tokens[first - 1].startswith(_BODIES):
        first -= 1
    while last < len(tokens) and tokens[last] in BODY_AFTER:
        last += 1
    return first, last


def _called(name: str, before: str, after: str) -> bool:
    """Имя без «голосом» — исполнитель: творительный падеж, обращение перед глаголом, ошибка в падеже после него."""
    if name in PERFORMER_FORMS:
        return before not in _NOT_A_VOICE
    if name == "химера" and after in ASK_VERBS:
        return True
    return name in HEARD_AS and (before in ASK_VERBS or before.startswith(("рэп", "реп")))


def _not_asked(tokens: Sequence[str], spot: Span) -> bool:
    """О голосе Химеры спрашивают, от него отказываются или меняют голос самого робота."""
    before = tokens[:spot[0]]
    if any(token in kn.QUESTION_LEADS and tail not in kn.CREATURE_INDEFINITE_TAILS
           for token, tail in zip(before, (*before[1:], ""))):
        return True
    near = (*before, *tokens[spot[1]:spot[1] + 1])
    return "не" in before[-2:] or bool(set(tokens) & _STOPS) or any(
        token.startswith(kn.VOICE_ENGINE_VERB_STEMS) for token in near)


def _bare(word: str) -> str:
    """Слово без знаков препинания, строчными."""
    return " ".join(name_tokens(word))


_BODIES: Tuple[str, ...] = tuple(stem for stems in BODY_STEMS.values() for stem in stems)
#: Перед творительным падежом — уже не голос: «вместе с химерой», «он был химерой».
_NOT_A_VOICE: FrozenSet[str] = frozenset((*kn.CREATURE_NOT_ASKED_AFTER, *kn.CREATURE_PREDICATE_VERBS))
_STOPS: FrozenSet[str] = frozenset(("хватит", "довольно", "достаточно", "прекрати", "перестань"))

__all__: List[str] = ["chimera_order", "chimera_spot", "chimera_tale", "chimera_voice", "without_chimera"]
