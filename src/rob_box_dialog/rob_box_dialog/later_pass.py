"""«Передай Маше, что ужин готов»: ни часа, ни «когда придёт», а это дело до встречи с ней (``later``, ADR-0182).

На такие слова срез открывал только поиск знакомого, и робот предлагал ехать искать. Искать он едет, когда просят: «найди Машу и передай ей…».
Кому и что передать, сказано в самой реплике, поэтому дело ставит код (:func:`order`). Живая модель с тем же тулом говорила слова в пустоту,
переспрашивала, где Маша, или обещала и не записывала - 8 ответов из 16 (сухой стенд 28.12.2026).
"""

from __future__ import annotations

import re
from typing import Dict, List, NamedTuple, Sequence

from rob_box_dialog.later_meet import asks_at
from rob_box_dialog.person_names import is_name, same_person, seen

_TOKEN = re.compile(r"[\w-]+|[,.;:!?—–]")
#: Чем просят передать слова другому.
_ASKS = frozenset("передай передайте передать сообщи сообщите сообщить напомни напомните".split())
#: ...и что говорят до этого: «слушай, ты не мог бы…».
_ORDERS, _LEADS = _ASKS - {"сообщить"}, frozenset(
    "слушай послушай пожалуйста будь добр добра ты вы можешь можете сможешь не мог могла бы прошу попрошу тебя а и ну ка так вот еще тогда если увидишь".split())
_DAY = frozenset("сегодня завтра послезавтра утром днем вечером".split())
_JOINS = frozenset("и а потом затем еще также заодно".split())
#: С чего начинаются сами слова.
_THEN = frozenset("что чтобы чтоб пусть".split())
#: Что говорят между просьбой и именем: «передай, пожалуйста, завтра Маше».
_BETWEEN = frozenset("пожалуйста пожалуй от меня нас еще также тоже потом там и а".split()) | _DAY
#: Привет идёт и до имени: «передай привет Маше».
_GREETS = frozenset("привет приветик спасибо поздравление поздравления благодарность пожелания большой большое огромный огромное горячий пламенный".split())
#: Кому передать, тут не сказано: «передай мне», «передай в чат», «сообщи всем», «передай ей».
_NOT_HIM = frozenset(
    "я ты он она они мне нам себе тебе вам ему ей им всем каждому кому никому это эту этот эти то все его ее их в во на по к ко с со о об обо про из за до "
    "для как когда если где сколько какой какая какие сейчас сразу ночью через срочно личности роботу "
    "управление руль команду команды сигнал задание задачу слово слова сообщение информацию данные фото файл ссылку погоду время новости результат".split())
#: Кому говорят и без имени: «передай маме ужин готов» - слово «что» распознавание теряет.
_KIN = frozenset("маме мамочке папе папочке бабушке бабуле дедушке деду брату братику сестре сестренке сыну дочке дочери мужу супругу супруге тете дяде "
                 "начальнику шефу боссу директору хозяину хозяйке соседу соседке товарищу".split())
#: Людей не один - хватит любого: «передай ребятам, что я уехал»; «кому-нибудь» - тоже.
_MANY = ("ам", "ям", "-нибудь", "-то", "-либо")
#: Имя - не длиннее: «товарищу Петру Сергеевичу».
_LONGEST = 3


class Passed(NamedTuple):
    """Кому и что передать, словами человека: «Маше», «ужин готов»."""

    whom: str = ""
    words: str = ""


def passed(text: str) -> Passed:
    """Просьба передать слова другому человеку; не она - пусто."""
    words = _TOKEN.findall(text or "")
    found = (_after(words[at + 1:]) for at, word in enumerate(words) if _plain(word) in _ASKS)
    return next((one for one in found if one.whom), Passed())


def whom(text: str) -> str:
    """Кому передать: «Маше», «дяде Марио»."""
    return passed(text).whom


def condition(text: str) -> str:
    """Чего ждать: «когда увидишь Машу»; не сказано кому - пусто."""
    one = whom(text)
    if _plain(one).endswith(_MANY):
        return "когда кто-нибудь придёт"
    return f"когда увидишь {seen(one)}" if one else ""


def order(request: str) -> Dict[str, str]:
    """Аргументы тула, если вся реплика (без имени робота) - просьба передать слова. Назван день, до неё говорили о другом или рядом ещё
    одна просьба («…и включи музыку») - пусто: разберёт модель."""
    words = _TOKEN.findall(request or "")
    at = next((at for at, word in enumerate(words) if _plain(word) in _ORDERS), len(words))
    one = _after(words[at + 1:])
    alone = all(_plain(word) in _LEADS or not word[:1].isalnum() for word in words[:at])
    between = [_plain(word) for word in words[at + 1:words.index(one.whom.split()[0], at)]] if one.whom else []
    unclear = not _DAY.isdisjoint([*between, *_plain(one.words).split()[:1]]) or _plain(one.words).startswith("и ")  # «маше и пете»
    if not alone or unclear or not one.words or _asks_more(one.words):
        return {}
    return {"do": "remind", "when": condition(request), "what": one.words}


#: «Скажи Маше, что ужин готов» - сказать сейчас, если она здесь; нет - передать при встрече (:func:`told_away`).
_TELL = re.compile(r"(?<!\w)скажи(?:те)?(?!\w)", re.IGNORECASE)


def told_away(request: str, faces: Sequence[str]) -> Dict[str, str]:
    """«Скажи Маше, что ужин готов», а за время фразы в кадре только знакомые лица и её среди них нет: дело до встречи, как «передай Маше…»
    (:func:`order`). Лиц нет (камера не видит, темно), есть незнакомое - может, это она, или она в кадре - пусто: сказать сейчас решит
    модель. ``faces`` - имена в кадре в нижнем регистре, незнакомое - ``#id`` (``Heard.faces``)."""
    found = _TELL.search(request or "")
    if found is None or not faces or any(face.startswith("#") for face in faces):
        return {}
    passing = f"{request[:found.start()]}передай{request[found.end():]}"
    asked, who = order(passing), whom(passing)
    return {} if not asked or any(same_person(who, face) for face in faces) else asked


def _asks_more(words: str) -> bool:
    """Есть ли в словах ещё просьба к роботу: «ужин готов и включи музыку»."""
    said = _TOKEN.findall(_plain(words))
    return any((said[at - 1] in _JOINS or not said[at - 1][:1].isalnum()) and asks_at(said, at) for at in range(1, len(said)))


def _after(rest: Sequence[str]) -> Passed:
    """Что стоит за «передай»: [привет] кому [что] слова."""
    start = next((at for at, word in enumerate(rest) if word[:1].isalnum() and _plain(word) not in _BETWEEN | _GREETS), len(rest))
    greeting = [word for word in rest[:start] if _plain(word) in _GREETS]
    end = _name_end([*rest, "."] if greeting else rest, start)  # «привет дяде Марио»: дальше - только имя
    if end == start:
        return Passed()
    return Passed(" ".join(rest[start:end]), " ".join(greeting) or _spoken(rest[end:]))


def _name_end(rest: Sequence[str], start: int) -> int:
    """Где кончается имя: дальше - «что», запятая или слово, которое не имя. Нет его - ``start``."""
    ends = (at for at in range(start, min(len(rest), start + _LONGEST + 1)) if not rest[at][:1].isalnum() or _plain(rest[at]) in _THEN | _GREETS | _BETWEEN)
    stop = next(ends, -1)
    if stop > start and not any(_plain(word) in _NOT_HIM for word in rest[start:stop]):  # «дяде Марио, что…»: чьё угодно имя
        return stop
    end = start
    while end < min(len(rest), start + _LONGEST) and _someone(rest[end]):
        end += 1
    return end


def _someone(word: str) -> bool:
    """Имя - или слово, которым зовут человека; с большой буквы («передай Шифу привет») - тоже имя."""
    return _plain(word) in _KIN or is_name(word) or word[:1].isupper()


def _spoken(rest: Sequence[str]) -> str:
    """Сами слова: «, что ужин в холодильнике» - «ужин в холодильнике», «чтобы зашла» - как есть."""
    words: List[str] = list(rest)
    while words and (not words[0][:1].isalnum() or _plain(words[0]) == "что"):
        words.pop(0)
    return re.sub(r" (?=[,.;:!?])", "", " ".join(words)).strip(" .!?")


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


__all__ = ["Passed", "condition", "order", "passed", "told_away", "whom"]
