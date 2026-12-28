"""Один ли это человек: «Степаныча» - «Степан Степанович», «Аню» - «Аня», «Машу» - «Мария», «Денис» - «Денчик» (ADR-0182).

Человека зовут как привыкли, а в лицо и по голосу робот знает его под тем именем, каким он представился. ``waypoint_names`` сравнивает
слова по общему началу от трёх букв и коротких имён («Аня» - «Аню», «Юля») не узнаёт, ``words.same_name`` - одно слово из словаря. Здесь
- имя целиком: падежи, краткие имена, отчества. Чистый модуль, без списка знакомых: его даёт хост.
"""

from __future__ import annotations

import functools
import re
from typing import Dict, FrozenSet, Iterable, List, Mapping, Set, Tuple

from rob_box_dialog.knowledge import KNOWN_FIRST_NAMES
from rob_box_dialog.waypoint_names import same_word, tokens

#: Краткое имя → полные. Чего здесь нет, то сравнивается как есть.
_SHORT: Mapping[str, str] = {
    "алекс": "александр алексей", "алеша": "алексей", "аня": "анна", "боря": "борис", "вадик": "вадим", "валера": "валерий валерия",
    "валя": "валентин валентина", "ваня": "иван", "варя": "варвара", "вася": "василий", "вика": "виктория", "виталик": "виталий",
    "витя": "виктор", "влад": "владислав", "вова": "владимир", "володя": "владимир", "галя": "галина", "гена": "геннадий",
    "гоша": "георгий", "гриша": "григорий", "данила": "даниил", "даня": "даниил", "даша": "дарья", "денчик": "денис", "дима": "дмитрий",
    "дэнчик": "денис", "женя": "евгений евгения", "жора": "георгий", "ира": "ирина", "катя": "екатерина", "коля": "николай",
    "костя": "константин", "ксюша": "ксения", "лена": "елена", "леня": "леонид", "лера": "валерия", "леша": "алексей", "лиза": "елизавета",
    "люба": "любовь", "люда": "людмила", "макс": "максим", "маша": "мария", "мила": "людмила", "миша": "михаил", "надя": "надежда",
    "настя": "анастасия", "наташа": "наталья наталия", "оля": "ольга", "паша": "павел", "петя": "петр", "рита": "маргарита", "рома": "роман",
    "саня": "александр", "саша": "александр александра", "света": "светлана", "серега": "сергей", "сережа": "сергей",
    "слава": "вячеслав ярослав владислав", "соня": "софия софья", "степа": "степан", "таня": "татьяна", "толик": "анатолий",
    "толя": "анатолий", "федя": "федор", "шура": "александр александра", "юля": "юлия", "юра": "юрий",
}
#: Падежные окончания имени по его последней букве; остальные - на согласную.
_CASES: Mapping[str, Tuple[str, str]] = {
    "а": ("а", "а ы и е у ой ою ей ею"), "я": ("я", "я и е ю ей ею"), "й": ("й", "й я ю ем е и"), "ь": ("ь", "ь я ю ем е и ью"),
}
_CONSONANT = ("", " а у ом ем е")
#: Беглая гласная: «Льва», «Павла».
_FLEETING: Mapping[str, str] = {"лев": "льв", "павел": "павл"}
#: Отчество, как его говорят: «Степанович» и «Степаныч», «Сергеевна».
_FATHER = re.compile(r"(?P<root>\w{2,}?)(?:(?:ов|ев)?ич|ыч)(?:а|у|ем|ом|е)?")
_FATHER_OF_HER = re.compile(r"(?P<root>\w{2,}?)(?:овн|евн|иничн|ичн)(?:а|ы|е|у|ой|ою)")
#: Отчества, что в речи теряют половину: «Саныч» - «Александрович», «Палыч» - «Павлович».
_WORN: Mapping[str, str] = {"сан": "александр", "пал": "павл", "михал": "михайл", "ван": "иван"}
#: Кому - кого, по последней букве имени: «Маше» - «Машу», «Игорю» - «Игоря»; остальные - на согласную.
_WHOM: Mapping[str, Tuple[str, str]] = {"а": ("е", "у"), "я": ("е", "ю"), "й": ("ю", "я"), "ь": ("ю", "я")}
_WHOM_CONSONANT = ("у", "а")
#: ...и слово не из словаря имён: «начальнику», «маме», «Седому усачу». «Шифу» и «Марио» не склоняются.
_WHOM_ENDS = (("ому", "ого"), ("ему", "его"), ("ии", "ию"), ("у", "а"), ("ю", "я"), ("е", "у"))
_WHOM_ODD: Mapping[str, str] = {"шифу": "Шифу", "тете": "тётю", "дяде": "дядю", "бабуле": "бабулю", "дедуле": "дедулю", "матери": "мать", "дочери": "дочь"}
#: Как зовут не имя, а человека при нём: «тётя Оля», «товарищ Шифу».
_TITLES = frozenset("тетя тетю тети тете дядя дядю дяди дяде товарищ товарища товарищу господин госпожа баба бабушка дед дедушка".split())


def same_person(said: str, name: str) -> bool:
    """Все слова одного имени нашлись в другом: «Сергей Иванович» - «Сергей», но не «Сергей Петрович»."""
    ours, theirs = _words(said), _words(name)
    return bool(ours and theirs) and (_all_in(ours, theirs) or _all_in(theirs, ours))


def known_person(said: str, names: Iterable[str]) -> bool:
    """Есть ли такой среди знакомых."""
    return any(same_person(said, name) for name in names)


def is_name(word: str) -> bool:
    """Имя или отчество в любом падеже."""
    said = word.lower().replace("ё", "е")
    return said in _forms() or bool(_father(said))


def seen(whom: str) -> str:
    """Кому - кого: «маше» - «Машу», «дяде марио» - «дядю Марио», «Петру Сергеевичу» - «Петра Сергеевича»."""
    words, titled = [], False
    for word in whom.split():
        him = _seen(word)
        words.append(him.capitalize() if titled else him)
        titled = word.lower().replace("ё", "е") in _TITLES
    return " ".join(words)


def _seen(word: str) -> str:
    said = word.lower().replace("ё", "е")
    if said in _WHOM_ODD:
        return _WHOM_ODD[said]
    for name in sorted(_forms().get(said, ())):
        to_whom, him = _WHOM.get(name[-1], _WHOM_CONSONANT)
        stem = _FLEETING.get(name, name[:-1] if name[-1] in _WHOM else name)
        if said == stem + ("и" if name.endswith("ия") else to_whom):
            return (stem + him).capitalize()
    end, him = next(((end, him) for end, him in _WHOM_ENDS if said.endswith(end) and len(said) > len(end) + 1), ("", ""))
    changed = word[:len(word) - len(end)] + him
    return changed.capitalize() if _father(said) else changed


def _words(name: str) -> List[str]:
    words = tokens(name)
    return [word for word in words if word not in _TITLES] or list(words)


def _all_in(ours: List[str], theirs: List[str]) -> bool:
    return all(any(_same(word, other) for other in theirs) for word in ours)


def _same(one: str, other: str) -> bool:
    if one == other:
        return True
    father, his = _father(one), _father(other)
    if father or his:
        return father == his
    names, others = _names(one), _names(other)
    return not names.isdisjoint(others) if names or others else same_word(one, other)  # «Марио» - не «Мария», хотя и похож


def _father(word: str) -> str:
    """Отчество без падежа и просторечия: «степаныча» и «степановичем» - «степан», «петровну» - «петр.она»; не отчество - пусто."""
    for form, mark in ((_FATHER, ""), (_FATHER_OF_HER, ".она")):
        found = form.fullmatch(word)
        if found and word not in KNOWN_FIRST_NAMES:
            root = found["root"].rstrip("ьи")
            return _WORN.get(root, root) + mark
    return ""


def _names(word: str) -> FrozenSet[str]:
    """Полные имена, которыми может быть это слово: «сашу» - «александр» и «александра», «лене» - «елена» и «леонид»."""
    found: Set[str] = set()
    for name in _forms().get(word, ()):
        found.update(_SHORT.get(name, name).split())
    return frozenset(found)


@functools.lru_cache(maxsize=1)
def _forms() -> Dict[str, Set[str]]:
    """Падежная форма → имена словаря."""
    forms: Dict[str, Set[str]] = {}
    for name in KNOWN_FIRST_NAMES | set(_SHORT):
        last, endings = _CASES.get(name[-1], _CONSONANT)
        stem = _FLEETING.get(name, name[:len(name) - len(last)])
        for form in (name, *(stem + ending for ending in endings.split())):
            forms.setdefault(form, set()).add(name)
    return forms


__all__ = ["is_name", "known_person", "same_person", "seen"]
