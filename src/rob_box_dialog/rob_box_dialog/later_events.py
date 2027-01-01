"""Чего ждёт дело на потом, кроме часа и человека (``later``, ADR-0182): «когда увидишь кошку, пришли фото», «когда отключу провод,
поезжай в столовую», «когда закончится песня, расскажи анекдот», «когда освободишься, спой», «когда все уйдут, выключи музыку», «когда я скажу
вечеринка, включи музыку» (``later_spoken``), «когда залает собака, скажи» (``later_hear``), «когда подниму руку, подъезжай»
(``later_sign``).

Кошку, собаку и мяч узнаёт детектор камеры - о них, как и о людях, говорит диалог (``rob_box_dialog_host.meet_watch``). Он же говорит,
что все ушли: столько никого не видно и не слышно (:data:`LEFT_S`). Кто именно ушёл, не понять - отвернулся человек или вышел, - поэтому
«когда Маша уйдёт» и «когда я уйду» значат одно: рядом никого. Провод и музыку видит сам владелец списка (:class:`OwnState`). Встреча с событием - та же :class:`~rob_box_dialog.later_meet.Meeting`, только
вместо имени ключ: «*cat», «*unplugged».

Полон ли заряд, робот не знает: на проводе вольты говорят о зарядном устройстве, а не о батарее (``rob_box_core.battery``). О севшей
батарее он скажет и без просьбы. Поэтому «когда зарядишься» и «когда сядет батарея» - честный отказ (:func:`why_not`).
"""

from __future__ import annotations

import re
import time
from typing import Callable, Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog import later_hear, later_meet, later_sign, later_spoken, phrases
from rob_box_dialog.later_meet import ANYONE, Meeting
from rob_box_dialog.waypoint_names import same_word
from rob_box_dialog.when import names_moment

#: Перемены у самого робота: провод зарядки, конец музыки - и то, что он договорил и доехал.
UNPLUGGED, PLUGGED, MUSIC_OVER, FREE = "*unplugged", "*plugged", "*music_over", "*free"
#: Все ушли: никого не видно и не слышно столько, с, - как лицо перед сном (ADR-0174). При людях так бывает, но редко: раз за шесть
#: часов рабочего дня (журнал лица, 27.12.2026).
LEFT, LEFT_S = "*left", kn.SOCIAL_SLEEP_AFTER_S
#: Что узнаёт детектор камеры (класс COCO, ``VisionEvent.class_name``): как это называют и кого тогда робот видит.
THINGS: Mapping[str, Mapping[str, str]] = {
    "cat": {"кошка": "кошку", "кот": "кота", "котик": "котика", "котёнок": "котёнка", "кошечка": "кошечку"},
    "dog": {"собака": "собаку", "пёс": "пса", "пёсик": "пёсика", "щенок": "щенка", "собачка": "собачку"},
    "bird": {"птица": "птицу", "птичка": "птичку", "голубь": "голубя", "попугай": "попугая"},
    "sports ball": {"мяч": "мяч", "мячик": "мячик"},
    "teddy bear": {"мишка": "мишку", "медвежонок": "медвежонка", "игрушка": "игрушку"},
    "bottle": {"бутылка": "бутылку"},
    "cup": {"кружка": "кружку", "чашка": "чашку", "стакан": "стакан"},
    "backpack": {"рюкзак": "рюкзак"},
    "handbag": {"сумка": "сумку", "сумочка": "сумочку"},
    "suitcase": {"чемодан": "чемодан"},
    "umbrella": {"зонт": "зонт", "зонтик": "зонтик"},
    "cell phone": {"телефон": "телефон", "смартфон": "смартфон"},
    "book": {"книга": "книгу", "книжка": "книжку"},
    "skateboard": {"скейт": "скейт", "скейтборд": "скейтборд"},
}
#: Кто приходит сам: «когда придёт кот», «если мимо пробежит собака». Мяч и сумку можно только увидеть.
_ANIMALS, _PASSES = ("cat", "dog", "bird"), ("пробеж", "пробега", "пройд", "проход", "пролет", "промельк", "прокрад")
#: Формы, что по окончанию не узнать: «пса» - «пёс».
_IRREGULAR = {"пса": "пёс", "псу": "пёс", "псом": "пёс", "псы": "пёс", "псов": "пёс"}

_TOKEN = re.compile(r"[\w-]+|[,.;:!?—–]")
_SENTENCES = re.compile(r"[^.!?…]+[.!?…]*")
_LEADS = frozenset("когда если едва".split())
_WIRE = ("провод", "шнур", "кабел", "зарядк", "заряд", "розетк", "питани")
_OFF = ("отключ", "отсоедин", "вытащ", "вытян", "выдерн", "выдерг", "сним", "снял", "сняли", "выну", "вынеш", "вынут", "убер", "отцеп",
        "слез", "съед", "отстегн", "сойд")
_ON = ("подключ", "подсоедин", "воткн", "вставл", "вставиш", "вставят", "постав", "встан")
_MUSIC = ("песня", "музыка", "трек", "сет", "мелодия", "композиция", "концерт", "играть", "петь")
_ENDS = ("законч", "кончи", "кончат", "стихн", "стихл", "смолк", "замолк", "замолч", "прекрат", "останов", "выключ", "отключ", "утихн")
_SUNG = ("допо", "доигра")
_RELEASED = ("освобод", "договори", "доскаж", "дорасска", "закончиш", "закончите", "управиш")
_TOLD = ("сказка", "рассказ", "история", "стих", "стихотворение", "анекдот", "экскурсия", "выступление")
_GOES, _STEPS_OUT = ("уйд", "ушел", "ушл", "уход", "уед", "уех", "разойд", "разош", "разъед", "опусте"), ("выйд", "вышел", "вышл")
#: Кто выходит: «выйдет новая серия» - не человек.
_PEOPLE = frozenset("я мы он она они все люди народ гости".split())
_BATTERY = ("батаре", "аккумулятор", "заряд")
_CHARGED = ("зарядиш", "зарядит", "зарядил", "заряж", "подзаряд", "дозаряд")
_LOW = ("сяд", "садит", "сел", "кончи", "законч", "остан", "иссяк")
#: Слова о том, что робот увидел, кроме самого предмета: «я увидел твою сумку», «кошка у меня в кадре».
_AROUND = frozenset("я ты вы у в на с перед мной меня мою моя мой мое твоя твою твой твое ваша вашу ваш наша нашу его ее их кадр кадре камере камерой "
                    "есть уже тут там видишь видел появилась появился появилось".split())
#: Слова условия - словами робота: «отключу провод» - «отключишь провод».
_TURNED: Mapping[str, str] = {
    "отключу": "отключишь", "отсоединю": "отсоединишь", "вытащу": "вытащишь", "вытяну": "вытянешь", "выдерну": "выдернешь",
    "сниму": "снимешь", "выну": "вынешь", "уберу": "уберёшь", "отцеплю": "отцепишь", "отстегну": "отстегнёшь", "подключу": "подключишь",
    "подсоединю": "подсоединишь", "воткну": "воткнёшь", "вставлю": "вставишь", "поставлю": "поставишь", "выключу": "выключишь",
    "остановлю": "остановишь", "слезешь": "слезу", "съедешь": "съеду", "сойдешь": "сойду", "встанешь": "встану", "будешь": "буду",
    "освободишься": "освобожусь", "договоришь": "договорю", "доскажешь": "доскажу", "дорасскажешь": "дорасскажу", "допоешь": "допою",
    "доиграешь": "доиграю", "закончишь": "закончу", "управишься": "управлюсь", "замолчишь": "замолчу", "уйду": "уйдёшь", "уеду": "уедешь",
    "выйду": "выйдешь", "мы": "вы", "уйдем": "уйдёте", "уедем": "уедете", "разойдемся": "разойдётесь", "останешься": "останусь",
}
#: Перемена держится столько, с, - тогда это перемена, а не пауза между песнями и не дрожь вольтметра.
SETTLE_S = 3.0


def is_event(key: str) -> bool:
    """Ключ события, а не имя человека и не «кто угодно»."""
    return key.startswith(ANYONE) and key != ANYONE


def is_thing(key: str) -> bool:
    """Предмет или зверь перед камерой."""
    return is_event(key) and key[1:] in THINGS


def of_dialogue(key: str) -> bool:
    """Замечает диалог: человека, кошку, лай, поднятую руку и что все ушли. Остальное видит сам список."""
    return not is_event(key) or is_thing(key) or later_hear.is_sound(key) or later_sign.is_sign(key) or key == LEFT


def awaited(said: str, heard: str = "", told: bool = False, promise: str = "") -> Optional[Meeting]:
    """Чего ждать по словам условия ``said``: события или человека (``later_meet.meeting``); ни того, ни другого - ``None``. ``told`` -
    условие пересказала модель, ``heard`` - слова самого человека. Условие в них одно - событие берём оттуда: «если никого не будет»
    модель пересказала наоборот, «когда кто-нибудь придёт» (1 из 4, сухой стенд 28.12.2026); человека - только если её не понять:
    «когда я вернусь» - «когда ты вернёшься». «Каждый раз» бывает и в ``promise``."""
    spoken = later_spoken.awaited(said, heard, told)
    if spoken is not None:
        return spoken
    own = awaited(heard, promise=promise) if told and _conditions(said) and _conditions(heard) == 1 else None
    if own is not None and is_event(own.who):
        return own
    clause = _truly(_clause(said, told), heard)
    if clause is None or not clause.key:
        return later_meet.meeting(said, f"{heard} {promise}", told) or own
    again, words = later_meet.each_time(f"{said} {heard} {promise}"), clause.words
    if _plain(words[0]) == "как" and _plain(words[1]) != "только":  # «как увидишь кота» - «когда увижу кота»
        words = ["когда", *words[1:]]
    signs = later_sign.is_sign(clause.key)  # «когда помашу» - робот ждёт руки выше головы и так и говорит
    condition = later_sign.condition(words, again) if signs else later_meet.turned(words, again, {**_TURNED, **later_hear.TURNED})
    if clause.key in (PLUGGED, UNPLUGGED):  # «когда поставишь меня на зарядку» - модель и так сказала за робота
        condition = re.sub(r"(?<!\w)тебя(?!\w)", "меня", condition)
    return Meeting(clause.key, condition, again=again)


def waits(text: str) -> bool:
    """Просят ли сделать что-то при событии или встрече: «когда увидишь кошку, пришли фото»; «когда закончится песня?» - вопрос. О заряде
    робот откажет, но сделает это тул: без него модель обещает."""
    clause = _clause(text)
    return later_spoken.waits(text) or (later_meet.asks_more(clause.rest) if clause else later_meet.waits(text))


def why_not(said: str) -> str:
    """Почему этого события робот не дождётся - причина отказа; ничего особенного - пусто."""
    clause = _clause(said)
    if clause is None or clause.key:
        return ""
    words = [_plain(word) for word in clause.words]
    full = _has(words, _CHARGED) or _has(words, ("полн", "полон")) or _has(words, ("зарядк",)) and _has(words, ("законч", "кончи"))
    return "later_charged" if full else "later_low"


def without(text: str) -> str:
    """Дело без условия: «пришлю фото, когда увижу кошку» - «пришлю фото», «увижу собаку - полаю» - «полаю»."""
    clause = _clause(text, told=True)
    if clause is None or not clause.key:
        return later_spoken.without(text) or _after_sight(text) or later_meet.without(text)
    rest = later_meet.cut(text, clause.start, clause.end)
    return later_sign.to_him(rest) if later_sign.is_sign(clause.key) else rest


def _after_sight(text: str) -> str:
    """«Увижу собаку - полаю», «увижу твою сумку и скажу», «услышу стук - позову» - что после: условие тут без «когда»; его нет - пусто."""
    words = list(re.finditer(r"[\w-]+", text or ""))[:4]
    plain_first = _plain(words[0][0]) if words else ""
    if plain_first not in ("увижу", "замечу", "встречу", "услышу"):
        return ""
    seen = next((word for word in words[1:] if _things(word[0]) or later_hear.names(word[0])), None)
    rest = text[seen.end():] if seen else ""
    if plain_first == "услышу":  # «услышу, что плачет малыш, - напишу»: кто плачет, стоит и после самого звука
        rest = re.split(r"[,—–]", rest, maxsplit=1)[-1]
    return re.sub(r"^(?:[\s,:—–-]+|(?:и|то|сразу)(?!\w))+", "", rest)


def only_tells(text: str, said: str) -> bool:
    """Просят лишь сообщить о событии ``said``: «скажи», «сообщить, что кошка пришла»."""
    known = [word for word in said.split() if len(word) > 2]
    plain = [_plain(word) for word in said.split()]
    audible, shown = bool(later_hear.keys(plain)), bool(later_sign.key(plain))  # «сказать, что стучат» - но не «мяу» на кошку
    return all(word in _AROUND or later_meet.about_coming(word) or _things(word) or audible and later_hear.names(word)
               or shown and later_sign.names(word) or any(same_word(word, _plain(one)) for one in known)
               for word in re.findall(r"[\w-]+", _plain(text)))


def several(said: str) -> bool:
    """Ждать просят сразу нескольких: «когда увидишь кошку или собаку», «когда постучат или позвонят в дверь»."""
    sounds = later_hear.keys([_plain(word) for word in said.split()])
    return len(sounds) > 1 or not sounds and len({thing for word in said.split() for thing in _things(word)}) > 1


def of_now(speech: str) -> str:
    """Слова робота без тех, где он говорит о деле на потом: «Жду кошку: когда увижу - пришлю фото» - рассказ, а не обещание прислать
    сейчас (робот, 28.12.2026: на «что у тебя запланировано?» верный ответ модели отбили дважды - «Этого я не сделал»)."""
    return "".join(one for one in sentences(speech) if awaited(one, told=True) is None and not names_moment(one)).strip()


def sentences(speech: str) -> List[str]:
    """Слова робота по предложениям."""
    return _SENTENCES.findall(speech or "")


def happened(key: str, said: str = "") -> str:
    """Что случилось, вслух: «Вижу кошку.», «Провод отключили.»; ``said`` - условие словами робота: кошку в нём могли назвать котом."""
    if later_spoken.is_spoken(key):
        return phrases.text("later.happened.said", word=later_spoken.shown(said))
    if not is_thing(key):
        return phrases.text(f"later.happened.{key[1:]}")
    names = THINGS[key[1:]]
    named = next((name for word in said.split() for name in names if _is_name(word, name)), next(iter(names)))
    return phrases.text("later.happened.thing", what=names[named])


def already(key: str, charging: Optional[bool]) -> bool:
    """Ждать нечего: провод и так отключён - или и так на зарядке."""
    return charging is not None and key == (PLUGGED if charging else UNPLUGGED)


class Turned(NamedTuple):
    """Перемена у робота: ``key`` - какая, ``lasted`` - сколько секунд до неё было наоборот, ``ago`` - сколько прошло."""

    key: str
    lasted: float
    ago: float


class OwnState:
    """Провод и музыка: что переменилось. ``charging`` и ``playing`` отвечают ``None``, пока сами не знают: узел только поднялся - это не
    перемена."""

    def __init__(self, charging: Callable[[], Optional[bool]], playing: Callable[[], Optional[bool]],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._ask = {(PLUGGED, UNPLUGGED): charging, ("", MUSIC_OVER): playing}
        self._now: Dict[Tuple[str, str], Tuple[bool, float]] = {}  # что известно и с какой секунды
        self._next: Dict[Tuple[str, str], float] = {}  # с какой секунды наоборот: ещё не верим

    def turned(self) -> List[Turned]:
        """Что переменилось с прошлого вопроса; зовут раз в секунду."""
        return [event for keys, ask in self._ask.items() for event in self._step(keys, ask())]

    def _step(self, keys: Tuple[str, str], fresh: Optional[bool]) -> List[Turned]:
        now = self._clock()
        if fresh is None:
            return []
        value, since = self._now.setdefault(keys, (fresh, now))
        if fresh == value:
            self._next.pop(keys, None)
            return []
        began = self._next.setdefault(keys, now)
        if now - began < SETTLE_S:
            return []
        self._now[keys] = (fresh, self._next.pop(keys))
        key = keys[0] if fresh else keys[1]
        return [Turned(key, began - since, now - began)] if key else []


class _Clause(NamedTuple):
    """Условие в словах: ``key`` - какое событие (о заряде - пусто: его робот не заметит), сами слова, где они стоят в тексте и что осталось
    без них."""

    key: str
    words: List[str]
    start: int
    end: int
    rest: List[str]


def _conditions(text: str) -> int:
    """Сколько в словах условий."""
    words = [_plain(word) for word in _TOKEN.findall(text or "")]
    return sum(word in _LEADS or word == "как" and words[at + 1:at + 2] == ["только"] for at, word in enumerate(words))


def _truly(clause: Optional[_Clause], heard: str) -> Optional[_Clause]:
    """Событие, как его назвал сам человек: на «когда поставлю тебя на зарядку» модель прислала «когда отключу провод» (1 из 4, сухой стенд
    28.12.2026). Условий в его словах несколько - верим модели."""
    named = [one for one in _clauses(heard) if one.key]
    keys = {one.key for one in named}
    return named[0] if clause and clause.key and len(keys) == 1 and clause.key not in keys else clause


def _clauses(text: str) -> List[_Clause]:
    """Все условия о событиях в словах."""
    found: List[_Clause] = []
    rest = text or ""
    while True:
        clause = _clause(rest)
        if clause is None:
            return found
        found.append(clause)
        rest = rest[clause.end:]


def _clause(text: str, told: bool = False) -> Optional[_Clause]:
    """Первое условие о событии: «когда увидишь кошку», «после этой песни», «как только отключу провод»."""
    found = list(_TOKEN.finditer(text or ""))
    words = [token[0] for token in found]
    words = later_meet.asked(words) if told else words
    for start in range(len(words)):
        if not _leads(words, start):
            continue
        end = later_meet.clause_end(words, start + 1)
        more = later_hear.further(words, start, end)
        end = later_meet.clause_end(words, more) if more else end
        inside = [word for word in words[start:end] if word[:1].isalnum()]
        key = _key(inside)
        if key or _of_charge(inside):
            first = start - 2 if start > 1 and [_plain(word) for word in words[start - 1:start + 1]] == ["того", "как"] else start  # «после того…»
            return _Clause(key, inside, found[first].start(), found[end - 1].end(), words[:first] + words[end:])
    return None


def _leads(words: Sequence[str], start: int) -> bool:
    """«Когда», «если», «после песни», «при виде», «как только» - и «как увидишь», «как залает собака»."""
    lead = _plain(words[start])
    before = _plain(words[start - 1]) if start else ""
    after = _plain(words[start + 1]) if start + 1 < len(words) else ""
    if lead == "как":
        return before == "того" or after == "только" or later_meet.is_seen(after) or later_hear.will_sound(words[start + 1:start + 4])
    if lead == "кто":  # «подъезжай к тому, кто поднимет руку»
        return later_sign.of_whom(next((_plain(word) for word in reversed(words[:start]) if word[:1].isalnum()), ""), lead)
    return lead in _LEADS or lead == "после" and after != "того" or lead == "при" and after == "виде"


def _of_charge(words: Sequence[str]) -> bool:
    """«Когда зарядишься», «когда сядет батарея»: такого робот не заметит, и отказ у него свой."""
    plain = [_plain(word) for word in words]
    if plain[0] in ("после", "кто") or any(map(_things, plain)):  # «когда телефон зарядится» - не о роботе
        return False
    return _has(plain, (*_CHARGED, "разряд")) or _has(plain, _BATTERY) and _has(plain, (*_LOW, "полн", "полон"))


def _key(words: Sequence[str]) -> str:
    """Какое событие в словах условия; никакого - пусто."""
    plain = [_plain(word) for word in words]
    if plain[0] == "кто":  # «подъезжай к тому, кто поднимет руку»
        return _sign(plain)
    if plain[0] == "после":
        return MUSIC_OVER if len(plain) < 5 and _of_music(plain) else ""
    if "никого" in plain or "никто" in plain:
        return LEFT if "не" in plain and _has(plain, ("буд", "остан")) else ""
    if "не" in plain or _of_charge(words):
        return ""
    if _has(plain, _WIRE):
        return _wire(plain)
    return _noticed(words, plain) or (LEFT if _gone(words, plain) else "")


def _noticed(words: Sequence[str], plain: Sequence[str]) -> str:
    """Что услышит, что закончится, что увидит: «залает собака» (``later_hear``), «закончится песня», «увидишь мяч», «помашу»
    (``later_sign``)."""
    heard = next((f"{ANYONE}{sound}" for sound in later_hear.keys(plain)), "")
    return heard or _over(plain) or _seen(words, plain) or _sign(plain)


def _sign(plain: Sequence[str]) -> str:
    """«Подниму руку», «помашу»."""
    sign = later_sign.key(plain)
    return f"{ANYONE}{sign}" if sign else ""


def _gone(words: Sequence[str], plain: Sequence[str]) -> bool:
    """«Все уйдут», «я уйду», «Маша уедет», «останешься один» - рядом никого не будет. «Уйдёшь» - о самом роботе, а дождь и поезд уходят без
    людей."""
    if _has(plain, ("остан", "буд")):
        return not {"один", "одна"}.isdisjoint(plain)
    steps = _STEPS_OUT if "из" in plain or not _PEOPLE.isdisjoint(plain) or any(word[0].isupper() for word in words[1:]) else ()
    goes = [word for word in plain if word.startswith((*_GOES, *steps)) and not word.endswith(("ешь", "ете"))]
    return bool(goes) and "тобой" not in plain and not any(map(later_meet.lifeless, words[1:]))


def _wire(plain: Sequence[str]) -> str:
    """«Отключу провод», «будешь без провода» - «поставлю на зарядку»."""
    if _has(plain, _OFF) or "без" in plain:
        return UNPLUGGED
    return PLUGGED if _has(plain, _ON) else ""


def _over(plain: Sequence[str]) -> str:
    """«Закончится песня», «допоёшь» - «освободишься», «закончится сказка»."""
    if _has(plain, _SUNG) or _of_music(plain) and _has(plain, _ENDS):
        return MUSIC_OVER
    return FREE if _has(plain, _RELEASED) or _has(plain, _ENDS) and _of(plain, _TOLD) else ""


def _of_music(plain: Sequence[str]) -> bool:
    return _of(plain, _MUSIC)


def _of(plain: Sequence[str], names: Sequence[str]) -> bool:
    return any(same_word(word, name) for word in plain for name in names)


def _seen(words: Sequence[str], plain: Sequence[str]) -> str:
    """«Увидишь мяч», «придёт кот», «при виде собаки». С большой буквы - имя: «когда придёт Мишка»."""
    named = [thing for word in words[1:] if word[0].islower() for thing in _things(word)]
    sees = plain[:2] == ["при", "виде"] or any(later_meet.is_seen(word) or word.startswith(("появ", "покаж")) for word in plain)
    if not sees:
        comes = any(later_meet.is_coming(word) or word.startswith(_PASSES) for word in plain)
        named = [thing for thing in named if thing in _ANIMALS and comes]
    return f"{ANYONE}{named[0]}" if named else ""


def _things(word: str) -> List[str]:
    """Что называют этим словом: «кота» - cat."""
    return [thing for thing, names in THINGS.items() if any(_is_name(word, name) for name in names)]


def _is_name(word: str, name: str) -> bool:
    return _IRREGULAR.get(_plain(word)) == name or same_word(_plain(word), _plain(name))


def _has(words: Sequence[str], stems: Sequence[str]) -> bool:
    return any(word.startswith(tuple(stems)) for word in words)


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


__all__ = ["FREE", "LEFT", "LEFT_S", "MUSIC_OVER", "OwnState", "PLUGGED", "SETTLE_S", "THINGS", "Turned", "UNPLUGGED", "already", "awaited", "happened",
           "is_event", "is_thing", "of_dialogue", "of_now", "only_tells", "sentences", "several", "waits", "why_not", "without"]
