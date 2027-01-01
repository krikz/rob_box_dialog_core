"""Роли выступления и их голоса (ADR-0148 «код решает, LLM говорит»).

Модель называет героев выступления (``perform.cast``: имя и пол), а чья это реплика, пишет в ней самой: «Лиса:
Пойдём!» (:func:`lines`); сегмент без имени читает рассказчик (``""``). Отдельный список ролей по сегментам
(``perform.role_per_segment``) модель писала раньше реплик и сбивалась со счёта: 01.01.2027 на колонке «Смотрите, у меня
рекорд!» сказал рассказчик, а «склон кататься не умел» — мальчик, и так в трёх сказках из шести. Голоса ролям даёт этот
модуль, а не модель:

* у роли один голос на всё выступление, разных голосов звучит ровно столько, сколько ролей с репликами, плюс
  рассказчик — голосом робота (``""``). Сколько голосов есть, модель видит в схеме (``knowledge.with_cast``); человек
  назвал героев больше («пусть волк, лиса и медведь разговаривают») — лишние тоже говорят голосом робота;
* голос роли — первый свободный голос каталога ролей её пола, затем нейтральный, затем любой; каталог ролей приходит
  снаружи (``command.Busy``: реестр голосов звучащего провайдера без рассказчика и чужого языка - каст марафона
  нерусский, отдельного списка нет);
* песня и рэп ролей не имеют (``knowledge.PERFORM_ROLE_KINDS``): все куплеты — голосом робота. Живой случай 27.10:
  песня про енота шла двумя голосами через куплет — модель сама раскладывала ``voice_per_segment`` (Шифу: «каждый
  куплет разными голосами без причины — это очень напрягает; роли только когда нужны роли»);
* правка идущего выступления (``edit_pending``) роли не перекрашивает: голоса уже звучавших ролей (``fixed``) прежние.

Модуль не знает ни ROS, ни реестра голосов, ни команды: только имена, пол и голоса.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn

#: Каталог ролей: ``(голос, пол голоса)`` в порядке каталога; пол ``""`` — неизвестен.
Pool = Sequence[Tuple[str, str]]
#: Нарушение структуры ролей: ``(причина, подробность, допустимое)`` — валидатор команды делает из него ``Violation``.
Problem = Tuple[str, str, Tuple[str, ...]]

#: Причины нарушений (подсказки модели — ``command.HINTS``).
TALE_WITHOUT_CAST = "tale_without_cast"
BAD_CAST = "bad_cast"


@dataclass(frozen=True)
class Role:
    """Герой выступления: имя (им модель начинает его реплики) и пол (``ROLE_GENDERS``; ``""`` — не задан, подойдёт
    любой голос)."""

    name: str
    gender: str = ""


def _norm(name: str) -> str:
    return " ".join(str(name or "").casefold().replace("ё", "е").split())


_NARRATORS = frozenset(_norm(name) for name in kn.PERFORM_NARRATOR_ROLES)


def role_key(name: str) -> str:
    """Ключ роли: без регистра, ``ё`` = ``е``, пробелы схлопнуты; рассказчик (``PERFORM_NARRATOR_ROLES``) — ``""``."""
    key = _norm(name)
    return "" if key in _NARRATORS else key


def has_roles(kind: str) -> bool:
    """У выступления этого вида бывают роли (сказка, анекдот, басня); песня и рэп — нет."""
    return kind in kn.PERFORM_ROLE_KINDS


#: Имя перед репликой: «Лиса: Пойдём!», «Старый волк (сердито): — Стой!». Стоит в начале сегмента, строки или предложения.
#: Ремарка в скобках, звёздочки вокруг имени и тире прямой речи вслух не нужны и уходят вместе с ним.
_NAMED = re.compile(
    r"(?:\A|(?<=\n)|(?<=[.!?…] )|(?<=[.!?…][»\"] ))[\s*«\"—–]*"
    rf"(?P<name>[^\W\d_][\w' -]{{0,{kn.ROLE_NAME_MAX_CHARS - 1}}}?)"
    r"[\s*»\"]*(?:\([^()\n]*\)[\s*]*)?:[\s*]*(?:[—–]\s*)?")


#: Строка с тире после реплики с именем — уже не её герой: «Мама: Кто это был?⏎— Мой друг снеговик, — сказал Тёма.»
_DASHED = re.compile(r"\n\s*(?:[—–]|-\s)\s*")


def named(name: str, heroes: Sequence[str]) -> Optional[str]:
    """Кого называют перед репликой: герой из ``heroes`` — именем целиком или его частью, если она подходит ему одному
    («Мама» — «Мама-медведица»), рассказчик — ``""``. Никого из них — ``None``: «Лиса увидела: домик» говорит рассказчик."""
    key = role_key(name)
    if not key:
        return ""
    words = set(re.split(r"[\s-]+", key))
    near = ([hero for hero in heroes if role_key(hero) == key]
            or [hero for hero in heroes if words <= set(re.split(r"[\s-]+", role_key(hero)))])
    return near[0] if len({role_key(hero) for hero in near}) == 1 else None


def heroes_of(segments: Sequence[str], cast: Sequence[Role]) -> Tuple[str, ...]:
    """Чьи имена перед репликами — имена: герои ``cast`` и те, кого модель туда не вписала, а говорят они не раз
    («Продавец: …», «Продавец: …»). Незнакомое слово перед двоеточием однажды — речь рассказчика: «Мораль: …»."""
    heroes = tuple(role.name for role in cast if role_key(role.name))
    marks = [mark["name"] for segment in segments for mark in _NAMED.finditer(segment)]
    strangers = Counter(name for name in marks if name[0].isupper() and " " not in name and named(name, heroes) is None)
    return heroes + tuple(name for name, times in strangers.items() if times > 1)


def lines(segment: str, heroes: Sequence[str]) -> List[Tuple[Optional[str], str]]:
    """Сегмент по говорящим, без их имён: «Волк: Стой! Лиса: Сам стой!» — ``(Волк, "Стой!")`` и ``(Лиса, "Сам стой!")``.
    Слова до первого имени и чужая строка с тире — с ``None``: кто их говорит, в тексте не сказано."""
    marks = [(mark.start(), mark.end(), named(mark["name"], heroes)) for mark in _NAMED.finditer(segment)]
    marks = [(0, 0, None), *(mark for mark in marks if mark[2] is not None), (len(segment), 0, None)]
    out: List[Tuple[Optional[str], str]] = []
    for (_, begun, who), (end, _, _) in zip(marks, marks[1:]):
        own, *others = _DASHED.split(segment[begun:end], maxsplit=1) if who else (segment[begun:end],)
        out += [(who, own.strip()), *((None, other.strip()) for other in others)]
    return [line for line in out if line[1]] or out[-1:]


def replies(segments: Sequence[str], cast: Sequence[Role]) -> List[Tuple[int, Optional[str], str]]:
    """Выступление по репликам: номер сегмента, чья она (:func:`lines`), слова. Имён в тексте нет вовсе — пусто."""
    heroes = heroes_of(segments, cast)
    told = [(i, who, words) for i, segment in enumerate(segments) for who, words in lines(segment, heroes)]
    return told if any(who is not None for _, who, _ in told) else []


def whose(told: Sequence[Tuple[int, Optional[str], str]], listed: Sequence[str]) -> Tuple[str, ...]:
    """Чья каждая реплика :func:`replies`: чьё имя в ней, а без имени — рассказчика. Прислала модель и список ролей
    (``listed``: по сегментам, не той длины — пуст) — он говорит за реплики без имени, пока не спорит с именами."""
    trusted = bool(listed) and all(who is None or role_key(who) == role_key(listed[i]) for i, who, _ in told)
    return tuple(who if who is not None else listed[i] if trusted else "" for i, who, _ in told)


def speaking(roles: Sequence[str]) -> List[str]:
    """Ключи ролей с репликами (не рассказчик) в порядке первой реплики."""
    out: List[str] = []
    for key in map(role_key, roles):
        if key and key not in out:
            out.append(key)
    return out


def _unclaimed(pool: Pool, taken: set) -> List[Tuple[str, str]]:
    """Голоса каталога (с полом), которых нет в ``taken``, в порядке каталога."""
    return [(voice, sex) for voice, sex in pool if voice and voice not in taken]


def _free(pool: Pool, gender: str, taken: set) -> str:
    """Первый свободный голос каталога: своего пола, затем нейтральный, затем любой; свободных нет — ``""``."""
    free = _unclaimed(pool, taken)
    wants: Tuple[Optional[str], ...] = (gender, kn.ROLE_VOICE_ANY_GENDER, None) if gender else (None,)
    for want in wants:
        hit = next((voice for voice, sex in free if want is None or sex == want), "")
        if hit:
            return hit
    return ""


def assign(cast: Sequence[Role], roles: Sequence[str], pool: Pool,
           fixed: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Голос каждой роли с репликами: уже звучавшая в этом выступлении (``fixed``) — прежний, новая — свободный голос
    каталога (:func:`_free`); голоса ролей не повторяются. Каталог кончился — ``""`` (голос рассказчика); в правке
    идущего выступления валидатор такого не пропускает (:func:`problem`)."""
    fixed = dict(fixed or {})
    genders = {role_key(role.name): role.gender for role in cast}
    taken = set(fixed.values())
    out: Dict[str, str] = {}
    for key in speaking(roles):
        voice = fixed.get(key) or _free(pool, genders.get(key, ""), taken)
        out[key] = voice
        taken.add(voice)
    return out


def segment_voices(kind: str, cast: Optional[Sequence[Role]], roles: Optional[Sequence[str]], pool: Pool,
                   fixed: Optional[Mapping[str, str]] = None) -> Optional[Tuple[str, ...]]:
    """``voice_per_segment`` выступления — решение кода: песня и рэп, выступление без героев с репликами — ``None``
    (весь текст голосом робота); иначе голос роли сегмента, у рассказчика — ``""``."""
    if not has_roles(kind) or not roles or not speaking(roles):
        return None
    voices = assign(cast or (), roles, pool, fixed)
    return tuple(voices.get(role_key(name), "") for name in roles)


def voiced(roles: Optional[Sequence[str]], voices: Optional[Sequence[str]]) -> Dict[str, str]:
    """Роли выступления и их голоса (``ключ роли → голос``) по сегментам; рассказчик и голос робота — мимо."""
    return {role_key(name): voice for name, voice in zip(roles or (), voices or ()) if role_key(name) and voice}


def told_by(narrator: str, voices: Sequence[str]) -> Tuple[str, ...]:
    """Голоса сегментов, где вместо голоса робота (``""``: рассказчик и герои, которым голоса не хватило) —
    ``narrator``."""
    return tuple(voice or narrator for voice in voices)


def narrator_voice(roles: Optional[Sequence[str]], voices: Optional[Sequence[str]]) -> str:
    """Голос сегментов без героя, если он назван и у всех один («расскажи химерой», «спой голосом Алисы»); голос
    робота — ``""``."""
    voices = voices or ()
    own = {voice for voice, name in zip(voices, roles or ("",) * len(voices)) if not role_key(name)}
    return own.pop() if len(own) == 1 else ""


def free_voices(pool: Pool, fixed: Optional[Mapping[str, str]] = None) -> List[str]:
    """Голоса каталога ролей, не занятые героями идущего выступления (``fixed``: ключ роли → голос): по ним код даёт
    голоса новым героям (:func:`assign`) и по ним же валидатор считает, хватит ли голосов (:func:`problem`)."""
    return [voice for voice, _ in _unclaimed(pool, set((fixed or {}).values()))]


def problem(kind: str, segments: int, cast: Optional[Sequence[Role]], roles: Optional[Sequence[str]],
            pool: Pool = (), fixed: Optional[Mapping[str, str]] = None) -> Optional[Problem]:
    """Нарушение структуры ролей выступления вида с ролями (``has_roles``) или ``None``: у сказки нет ``cast``;
    реплика роли не из ``cast``; героев больше ``PERFORM_CAST_MAX``; в правке
    идущего выступления героев, которым ещё нужен голос, больше, чем свободных голосов каталога ролей (``pool``; пуст —
    каталог неизвестен, не сверяется). Голоса его героев (``fixed``, ``Busy.cast``) заняты и из каталога вычитаются, а
    сами эти герои нового голоса не просят: правка выступления с новым героем при маленьком каталоге (Silero: четыре
    голоса ролей) иначе давала герою голос рассказчика. В новом выступлении нехватка голосов — не нарушение: у Химеры их
    два, и 10 сказок и анекдотов из 12 шли на повтор (живая модель, 27.12.2026)."""
    if not has_roles(kind):
        return None
    if kind == "tale" and cast is None:
        return TALE_WITHOUT_CAST, f"{segments} сегментов без cast", ()
    names = tuple(dict.fromkeys(role.name for role in cast or () if role_key(role.name)))
    return _foreign_role(names, roles) or _too_many(names, roles or (), pool, fixed or {})


def _foreign_role(names: Tuple[str, ...], roles: Optional[Sequence[str]]) -> Optional[Problem]:
    """Реплика роли, которой нет в ``cast``."""
    known = {role_key(name) for name in names} | {""}
    for i, name in enumerate(roles or ()):
        if role_key(name) not in known:
            return BAD_CAST, f"role_per_segment[{i}]={name!r} нет в cast", (*names, "")
    return None


def _too_many(names: Tuple[str, ...], roles: Sequence[str], pool: Pool,
              fixed: Mapping[str, str]) -> Optional[Problem]:
    """Героев больше ``PERFORM_CAST_MAX``; в правке (``fixed``) героев без голоса больше, чем свободных голосов
    каталога ролей (каталог пуст — не сверяется). Герой с голосом в ``fixed`` нового голоса не просит
    (:func:`assign`)."""
    heroes = len({role_key(name) for name in names})
    if heroes > kn.PERFORM_CAST_MAX:
        return BAD_CAST, f"героев {heroes}, можно не больше {kn.PERFORM_CAST_MAX}", ()
    needing = len([key for key in speaking(roles) if not fixed.get(key)])
    free = len(free_voices(pool, fixed))
    if fixed and pool and needing > free:
        return BAD_CAST, (f"героев с репликами {needing}, свободных голосов для них {free}"
                          " (остальные заняты героями идущего выступления)"), ()
    return None


__all__ = ["BAD_CAST", "Pool", "Problem", "Role", "TALE_WITHOUT_CAST", "assign", "free_voices", "has_roles",
           "heroes_of", "lines", "named", "narrator_voice", "problem", "replies", "role_key", "segment_voices",
           "speaking", "told_by", "voiced", "whose"]
