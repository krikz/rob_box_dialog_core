"""«Сыграй X и спой»: отделить название вещи от просьбы её спеть (rob_box_project#4014, ADR-0176 репо робота).

«Сыграй полёт валькирий и спой его»: глагол «спой» увёл реплику в живое пение, форма хода закрыла ``request_music``,
и робот пел свой стишок под случайный бит - вещь, которую человек назвал, никто не искал. Голосом исполнителя робот её
не споёт, но ноты у него могут быть: мелодию играет синт, поёт хор (:mod:`rob_box_dialog.choir_ask`). Заказу для этого
нужно одно - название без слов о пении.

Решают слова человека, без модели (ADR-0148), слова - :func:`rob_box_dialog.words.name_tokens`, новой регулярки нет.
Разбор узкий: петь просят *ту же* вещь. «Сыграй калинку и спой катюшу», «…и спой погромче» - другая просьба, её
решает модель.

Каким голосом петь («…и спой женским голосом молодой китаянки») - способ, а не другая просьба. Голоса хор не меняет,
поэтому слова о нём - отдельно (``SungPiece.voice``): хост пишет в журнал, что из просьбы не исполнено.
"""

from __future__ import annotations

from itertools import takewhile
from typing import FrozenSet, List, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.chimera_offer import PLAY_FORMS
from rob_box_dialog.choir_ask import CHOIR_CALL_WORDS, CHOIR_SING_VERBS, CHOIR_WAYS, choir_name
from rob_box_dialog.tools_view import motion_named, requested_groups
from rob_box_dialog.words import name_tokens, without_forms

#: Глаголы, которыми просят только музыку. «Включи свет и спой» - не о пьесе, поэтому остальные глаголы игры отдельно.
SUNG_MUSIC_VERBS: FrozenSet[str] = frozenset((*PLAY_FORMS, "играй", "играйте"))
#: Тоже только о музыке, но названа вещь или стиль, решает уже название: «сгенерируй калинку и спой».
SUNG_MAKE_VERBS: FrozenSet[str] = frozenset(("сгенерируй", "сгенерируйте", "сгенерировать"))
#: Глаголы, которыми просят сыграть. «Сочини», «запиши», «сделай» - заказ новой песни, у неё нот в библиотеке нет.
SUNG_PLAY_VERBS: FrozenSet[str] = SUNG_MUSIC_VERBS | SUNG_MAKE_VERBS | frozenset(kn.PLAY_VERBS)
#: Обращение и вежливость до первого глагола: «робот, а можешь нам сыграть калинку и спеть».
SUNG_LEADS: FrozenSet[str] = CHOIR_CALL_WORDS | frozenset(
    (
        "мне",
        "нам",
        "ты",
        "вы",
        "пожалуйста",
        "теперь",
        "сейчас",
        "можешь",
        "можете",
        "можно",
        "сможешь",
        "сможете",
        "попробуй",
        "попробуйте",
    )
)
#: Союз перед вторым глаголом: «…и спой», «…а ты спой».
SUNG_JOINS: FrozenSet[str] = frozenset(("и", "а", "да"))
#: Слова между союзом и вторым глаголом: «…и сам потом спой».
SUNG_JOIN_EXTRAS: FrozenSet[str] = frozenset(
    ("ты", "вы", "сам", "сама", "мне", "нам", "потом", "затем", "заодно", "еще", "тоже", "пожалуйста")
)
#: Что бывает после «и спой», когда петь просят ту же вещь. Длинные формы раньше коротких: уходят целиком.
SUNG_TAILS: Tuple[str, ...] = (
    *(
        f"{same} {thing}"
        for same in ("ту же самую", "ту же", "эту же", "эту самую", "эту")
        for thing in ("песню", "мелодию", "композицию")
    ),
    "под эту музыку",
    "под музыку",
    "под нее",
    "под него",
    "со словами",
    "с вокалом",
    "голосом",
    "вслух",
    "его",
    "ее",
    "их",
    "это",
    "сам",
    "сама",
    "тоже",
    "мне",
    "нам",
    "пожалуйста",
    *kn.MUSIC_ADDRESS_WORDS,
    *CHOIR_WAYS,
)
#: Чем поют: «женским голосом», «с красивым вокалом». Без описания это просто «спой» (:data:`SUNG_TAILS`).
VOICE_WORDS: FrozenSet[str] = frozenset(("голосом", "вокалом"))
#: Голос одним словом: «спой басом».
VOICE_KINDS: FrozenSet[str] = frozenset(("басом", "баритоном", "тенором", "альтом", "сопрано", "фальцетом"))
#: Окончания слов «каким» перед голосом («низким мужским голосом») и «чьим» после него («голосом молодой китаянки»,
#: «старого пирата», «виктора цоя»). Вещь стоит в другом падеже: «спой женским голосом катюшу».
VOICE_LIKE_ENDS: Tuple[str, ...] = ("им", "ым")
VOICE_OF_ENDS: Tuple[str, ...] = ("а", "я", "ы", "и", "го", "ой", "ей", "ых", "их")
#: Описание голоса не длиннее: дальше уже другое.
VOICE_OF_MAX = 4
#: Предлог перед голосом: «с красивым вокалом».
VOICE_WITH: FrozenSet[str] = frozenset(("с", "со"))
#: На таком слове описание кончается: союз, обращение, «его», «пожалуйста» и глагол новой просьбы - «…женским голосом
#: включи мигалки».
VOICE_STOPS: FrozenSet[str] = (
    SUNG_JOINS
    | SUNG_JOIN_EXTRAS
    | SUNG_LEADS
    | frozenset(SUNG_TAILS)
    | frozenset((*kn.CHAT_ROBOT_ACT_VERBS, *kn.BEATBOX_ASK_VERBS, *kn.LIBRARY_REQUEST_VERBS))
    | frozenset((*kn.WAYPOINT_SAVE_VERBS, *kn.STOP_REST_VERBS))
)
#: Вещь не названа: «сыграй песню для мамы и спой», «сыграй свою любимую песню и спой».
SUNG_VAGUE_LEADS: FrozenSet[str] = frozenset(("для", "про"))
SUNG_VAGUE_ENDS: FrozenSet[str] = frozenset(("песню", "песенку", "мелодию", "композицию", "музыку", "вещь"))
#: Глагол просьбы без пения, когда сказанный библиотека не поймёт: «сгенерируй калинку» → «сыграй калинку».
ORDER_VERB = "сыграй"


class SungPiece(NamedTuple):
    """Вещь, которую просят и сыграть, и спеть: ``name`` - название, ``verb`` - каким глаголом просят сыграть,
    ``voice`` - каким голосом просят спеть, если сказано."""

    name: str
    verb: str
    voice: str = ""

    @property
    def order(self) -> str:
        """Та же просьба без пения - по ней вещь ищут в библиотеке: «сыграй полет валькирий»."""
        return f"{self.verb if self.verb in kn.PLAY_VERBS else ORDER_VERB} {self.name}"

    @property
    def only_music(self) -> bool:
        """Глаголом просят только музыку: «сыграй», но не «включи … и спой» - там вещь ещё надо узнать."""
        return self.verb in SUNG_MUSIC_VERBS or self.verb in SUNG_MAKE_VERBS


def sung_piece(text: str) -> Optional[SungPiece]:
    """Вещь, которую реплика просит и сыграть, и спеть; ``None`` - просят другое, что-то ещё или вещь не названа.

    «Сыграй X и спой (её)», «спой X и сыграй», «сыграй и спой X». Второй глагол ищется с конца: своё «и» остаётся в
    названии («сыграй яблони и груши и спой»).
    """
    words = list(name_tokens(text))
    while words and words[0] in SUNG_LEADS:
        words.pop(0)
    first, rest = (words[0], words[1:]) if words else ("", [])
    plays_first = first in SUNG_PLAY_VERBS
    if not plays_first and first not in CHOIR_SING_VERBS:
        return None
    second = _last_of(rest, frozenset(CHOIR_SING_VERBS) if plays_first else SUNG_MUSIC_VERBS)
    if second is None:
        return None
    before, after = rest[:second], rest[second + 1 :]
    if plays_first:
        after, voice = _without_voice(after, before)
    else:
        before, voice = _without_voice(before, after)
    name = choir_name(" ".join(_named(before, after)))
    if not name or name.split()[0] in SUNG_VAGUE_LEADS or name.split()[-1] in SUNG_VAGUE_ENDS:
        return None
    return SungPiece(name, first if plays_first else rest[second], voice)


def _last_of(words: Sequence[str], verbs: FrozenSet[str]) -> Optional[int]:
    """Место последнего глагола из ``verbs``; с отрицанием («…но не пой») или без глагола - ``None``."""
    at = next((at for at in range(len(words) - 1, -1, -1) if words[at] in verbs), None)
    return None if at is None or (at and words[at - 1] == "не") else at


def _without_voice(sung: Sequence[str], played: Sequence[str]) -> Tuple[List[str], str]:
    """Слова у «спой» без голоса и сам голос: «женским голосом молодой китаянки». Чей он, понятно, только когда вещь уже
    названа - до голоса или у «сыграй» (``played``): в «сыграй и спой женским голосом яблони и груши» дальше название.
    Голое «голосом» и слова другой просьбы («…женским голосом иди сюда») остаются на месте."""
    at = next((at for at, word in enumerate(sung) if word in VOICE_WORDS or word in VOICE_KINDS), None)
    if at is None:
        return list(sung), ""
    start = at
    while start and sung[start - 1].endswith(VOICE_LIKE_ENDS) and sung[start - 1] not in VOICE_STOPS:
        start -= 1
    if start and sung[start - 1] in VOICE_WITH:
        start -= 1
    end = at + 1
    if set((*played, *sung[:start])) - VOICE_STOPS:
        whose = list(takewhile(_tells_whose, sung[end : end + VOICE_OF_MAX]))
        asked = " ".join(whose)
        end += 0 if motion_named(asked) or requested_groups(asked) else len(whose)
    if set(sung[start:end]) <= VOICE_WORDS | VOICE_WITH:
        return list(sung), ""
    return [*sung[:start], *sung[end:]], " ".join(sung[start:end])


def _tells_whose(word: str) -> bool:
    """Слово после «голосом» говорит, чей он: «молодой», «китаянки»."""
    return word.endswith(VOICE_OF_ENDS) and word not in VOICE_STOPS


def _named(before: Sequence[str], after: Sequence[str]) -> Sequence[str]:
    """Слова о вещи: стоят до второго глагола («сыграй X и спой») или после обоих («сыграй и спой X»). Рядом просят ещё
    что-то - пусто. Без союза второй глагол бывает словом названия («сыграй пой ласточка пой»), поэтому хвост о той же
    вещи тогда обязателен: «сыграй калинку, потом спой её»."""
    end = len(before)
    while end and before[end - 1] in SUNG_JOIN_EXTRAS:
        end -= 1
    joined = bool(end) and before[end - 1] in SUNG_JOINS
    piece = before[: end - 1] if joined else before[:end]
    if joined and not piece:
        return after
    if without_forms(" ".join(after), SUNG_TAILS)[0].split():
        return ()
    return piece if joined or after else ()


__all__ = ["SungPiece", "sung_piece"]
