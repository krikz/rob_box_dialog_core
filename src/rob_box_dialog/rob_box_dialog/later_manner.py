"""«Когда увидишь Денчика, говори с ним на китайском»: манера разговора с человеком, а не одно дело (ADR-0182).

Робот 28.12.2026: узнал Денчика и поздоровался по-китайски - и только; дело до встречи кончалось на первом ответе. Просили говорить так
весь разговор и каждый раз, пока не отменят. Манера - дело каждой встречи без срока: при встрече код здоровается сам (:data:`GREETINGS`),
следующее приветствие - когда человек пропадёт на :data:`REARM_S`. Пока он рядом, к каждой его голосовой реплике код дописывает модели
пометку (:func:`note`): говорит он - по подтверждённому голосу, а голос не узнан - если за время фразы в кадре было одно лицо, и это он.

В деле хранится только ключ манеры из :data:`GREETINGS`, а не слова поручения: сохранённый текст не исполняется как команда. Просьбу
целиком ставит код по словам человека (:func:`request`), отмену «хватит говорить с Денчиком на китайском» - тоже. Чистый модуль.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import later_meet
from rob_box_dialog.address import ALONE_PHRASE, ASK_REPLY, GREETING_REPLY, VOICE
from rob_box_dialog.person_names import is_name, same_person

#: Манера - как её называет код; приветствие при встрече (``{name}`` - имя человека). Китайский - иероглифами: так его прочёл синтез 28.12.
GREETINGS: Mapping[str, str] = {
    "на китайском": "你好！很高兴见到你！",
    "на английском": "Hello, {name}! Nice to see you!",
    "на французском": "Bonjour, {name} ! Ravi de te voir !",
    "на немецком": "Hallo, {name}! Schön, dich zu sehen!",
    "на испанском": "¡Hola, {name}! ¡Qué alegría verte!",
    "на русском": "Привет, {name}!",
    "на вы": "Здравствуйте, {name}! Рад вас видеть.",
    "на ты": "Привет, {name}! Рад тебя видеть.",
    "стихами": "Здравствуй, {name}, вот и ты, - расцвели мои цветы!",
}
#: Как это говорят люди и распознавание: «по-китайски», «на китайском языке».
_SAID: Mapping[str, Tuple[str, ...]] = {
    "на китайском": ("на китайском языке", "на китайском", "по-китайски", "по китайски"),
    "на английском": ("на английском языке", "на английском", "по-английски", "по английски"),
    "на французском": ("на французском языке", "на французском", "по-французски", "по французски"),
    "на немецком": ("на немецком языке", "на немецком", "по-немецки", "по немецки"),
    "на испанском": ("на испанском языке", "на испанском", "по-испански", "по испански"),
    "на русском": ("на русском языке", "на русском", "по-русски", "по русски"),
    "на вы": ("на вы",),
    "на ты": ("на ты",),
    "стихами": ("стихами", "в рифму"),
}
_MODE_OF: Mapping[str, str] = {said: mode for mode, forms in _SAID.items() for said in forms}
#: Следующее приветствие - если его столько не было видно, с; и пока он рядом, не чаще.
REARM_S = 2 * 3600
#: Срок для версий, что поля ``manner`` не знают (откат робота): у них дело кончится через год. Эта версия держит манеру до отмены.
COMPAT_WINDOW_S = 365 * 86400
#: Пометка кода к реплике собеседника, с которым просили говорить так.
NOTE = "\n[Этого собеседника просили встречать {mode}: отвечай {mode}. Попросит перестать - отмени это тулом later.]"

#: Где человек говорит с роботом сам, вслух: чат и подхват бэклога - без пометки.
_LOCAL = (VOICE, ALONE_PHRASE, ASK_REPLY, GREETING_REPLY)
_MODE = "|".join(sorted(map(re.escape, _MODE_OF), key=len, reverse=True))
_VERB = r"(?:говори(?:те)?|разговаривай(?:те)?|общай(?:ся|тесь)|отвечай(?:те)?|обращай(?:ся|тесь))"
_STOP = (r"(?:(?:хватит|перестань|прекрати|не надо|больше не) (?:говорить|разговаривать|общаться|отвечать|обращаться)"
         r"|(?:больше )?не (?:говори|разговаривай|общайся|отвечай|обращайся)(?:те|сь|тесь)?)")
_PERSON = r"[а-яё-]+(?: [а-яё-]+){0,2}"
_DIRECT = re.compile(rf"(?P<verb>{_VERB}|{_STOP}) (?:с |со |к )?(?P<who>{_PERSON}) (?P<how>{_MODE})", re.I)
_STYLE = re.compile(rf"{_VERB} (?:(?:с|со|к) (?P<with>[а-яё-]+) |(?:ему|ей) )?(?P<how>{_MODE})", re.I)
#: «С ним», «с ней» - с тем, кого назвали в условии.
_HIM = frozenset("ним ней нему ней".split())
_CONDITION = re.compile(rf"(?:и )?(?:каждый раз,? )?(?:когда (?:увидишь|встретишь) {_PERSON}|при встрече с {_PERSON})", re.I)
#: Не имя: «говори со мной по-китайски» - о самом просящем, «с ним» - о ком, не сказано.
_NOT_NAMES = frozenset("ним ней ними нему мной мною нами вами тобой собой всеми каждым роботом кем".split())


class Rule(NamedTuple):
    """Просьба о манере: с кем (``whom`` - как сказали), условие словами человека (``when``), манера и не отмена ли это."""

    whom: str
    when: str
    mode: str
    stop: bool = False

    def arguments(self) -> Dict[str, str]:
        """Вызов тула ``later``, который ставит или снимает эту манеру."""
        return {"do": "cancel" if self.stop else "act", "when": self.when, "what": f"говори {self.mode}"}


def request(words: str) -> Optional[Rule]:
    """Вся реплика - просьба говорить с одним человеком так-то: «говори с Денчиком на китайском», «когда увидишь Денчика, говори с ним
    по-китайски»; или отмена: «хватит говорить с Денчиком на китайском». Разовое («скажи Денчику привет по-китайски»), просьба о себе и
    без имени - не она: ``None``."""
    clause = _clean(words)
    direct = _DIRECT.fullmatch(clause)
    if direct and _name(direct["who"]):
        who = _capital(direct["who"])
        stop = not re.match(_VERB, direct["verb"], re.I)
        return Rule(who, f"при встрече с {who}", _MODE_OF[direct["how"].lower()], stop)
    tail = _STYLE.search(clause)
    if tail is None or tail.end() != len(clause):
        return None
    prefix = clause[:tail.start()].rstrip(" ,")
    met = later_meet.meeting(prefix) if _CONDITION.fullmatch(prefix) else None
    if met is None or not met.who or not _name(met.who):
        return None
    other = (tail["with"] or "").lower()
    if other and other not in _HIM and not same_person(other, met.who):  # «когда увидишь Денчика, говори с Машей…» - о другом
        return None
    who = _capital(met.who)
    return Rule(who, prefix.replace(met.who, who), _MODE_OF[tail["how"].lower()])


def from_call(heard: str, args: Mapping[str, Any]) -> Optional[Rule]:
    """Вызов тула о манере: по словам человека ``heard`` - если тул зовут за тем же (поставить или снять); или по самим аргументам, срок
    и что сделать: «когда увидишь Денчика» + «говори с ним на китайском» - модель поняла просьбу, а в реплике было и другое."""
    do = str(args.get("do") or "")
    rule = request(heard)
    if rule is not None and rule.arguments()["do"] == do:
        return rule
    told = request(f"{args.get('when') or ''}, {args.get('what') or ''}")
    return told._replace(stop=do == "cancel") if told is not None and do in ("act", "cancel") else None


def mentioned(text: str, mode: str) -> bool:
    """В словах есть эта манера: «по-китайски», «на китайском языке» - о манере «на китайском»."""
    said = f" {_clean(text).lower()} "
    return any(f" {form} " in said for form in _SAID.get(mode, ()))


def greeting(mode: str, name: str) -> str:
    """Приветствие при встрече; манеры такой нет - пусто."""
    said = GREETINGS.get(mode, "")
    return said.format(name=name).replace(", !", "!").replace(",  ", " ") if name else said.replace(", {name}", "")


def matching(plans: Sequence[Any], name: str) -> str:
    """Манера, которую просили для ``name``; подходят несколько - ни одной: угадывать не будем."""
    found = {plan.manner for plan in plans if getattr(plan, "manner", "") in GREETINGS and not getattr(plan, "done", False)
             and same_person(getattr(plan, "meet", ""), name)}
    return found.pop() if len(found) == 1 else ""


def note(ports: Any, speaker: Any, faces: Sequence[str], source: str) -> str:
    """Пометка к реплике, если говорит тот, с кем просили говорить так: подтверждённый голос, а не узнан - одно лицо в кадре за время
    фразы. Спорный голос, чат, подхват - пусто."""
    state = getattr(speaker, "name_state", "")
    if source not in _LOCAL or state == "contested":
        return ""
    alone = faces[0] if len(faces) == 1 and not faces[0].startswith("#") else ""
    who = (getattr(speaker, "name", "") or "") if state == "confirmed" else alone
    plans = getattr(ports, "planned", None)
    mode = matching(tuple(plans() or ()), who) if who and callable(plans) else ""
    return NOTE.format(mode=mode) if mode else ""


def _clean(words: str) -> str:
    return " ".join((words or "").replace("ё", "е").replace("Ё", "Е").split()).strip(" .!?,")


def _name(words: str) -> bool:
    """Имя или имя с отчеством: «Денчиком», «Петром Сергеевичем»."""
    pieces = words.split()
    return bool(pieces) and all(word.lower() not in _NOT_NAMES and is_name(word) for word in pieces)


def _capital(words: str) -> str:
    return " ".join(word[:1].upper() + word[1:] for word in words.split())


__all__ = ["COMPAT_WINDOW_S", "GREETINGS", "NOTE", "REARM_S", "Rule", "from_call", "greeting", "matching", "mentioned", "note", "request"]
