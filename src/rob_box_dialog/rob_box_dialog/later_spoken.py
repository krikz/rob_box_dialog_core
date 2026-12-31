"""Условное слово (``later``, ADR-0182): «когда я скажу „вечеринка“, включи музыку и танцуй», «на слово „тревога“ мигай красным».

Без него робот обещал - «Договорились: скажете „смирно“ - замру» - и ничего не запоминал, а на «если я скажу фас, полай» лаял сразу (24 ответа
из 24, сухой стенд 28.12.2026). Слово - ещё одно событие (``later_events``), ключ - «*said вечеринка». Замечает его диалог, кодом и без модели
(``rob_box_dialog_host.later_registry``), и только целой фразой: «вечеринку!», «ну вот, вечеринка» - оно, «какая была вечеринка» - разговор.
Помнит, пока не отменят. Так же устроены сценарии колонки (krikz/rob_box_station#144).
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import later_hear
from rob_box_dialog.later_meet import Meeting, asks_at, asks_more, clause_end, cut, is_coming, is_seen
from rob_box_dialog.waypoint_names import same_word, tokens

#: Чем начинается ключ условного слова.
SPOKEN = "*said"
#: Сколько слов в нём бывает и сколько робот его помнит, с.
MOST_WORDS, KEPT_S = 6, 365 * 86400.0

_TOKEN = re.compile(r"[\w-]+|[,.;:!?—–]")
_QUOTED = re.compile(r"[\s,:—–-]*[«„“\"'](?P<words>[^«»„“”\"']+)[»“”\"']")
#: Что делают со словом. «Скажи» и «говорите» - просьбы, а не условие.
_SAYS = re.compile(r"скаж(?:у|ем|ет|ут|ешь|ете)|говор(?:ю|им|ит|ят|ишь)|произнес(?:у|ем|ет|ут|ешь)|крикн(?:у|ем|ет|ут|ешь)|крич(?:у|им|ит|ат)|"
                   r"у?слыш(?:у|им|ит|ишь|ите)|(?:на)?пиш(?:у|ем|ет|ут|ешь)|шепн(?:у|ет|ут)|прозвуч(?:ит|ат)|с?команду(?:ю|ет|ют)")
#: Скажет сам просящий; робот говорит ему - «скажешь».
_MINE = re.compile(r"(?!у?слыш|прозвуч)\w+(?:ю|у|ем|им|ешь|ишь|ете)")
#: «Когда ты скажешь» - о самом роботе; в пересказе модели - о просящем.
_ROBOT_SAYS = re.compile(r"(?:скаж|произнес|крикн|(?:на)?пиш)ешь|говоришь|скажете")
_LEADS = frozenset("когда если едва".split())
#: Кто говорит, - и ещё одно слово: имя.
_WHO = frozenset("я мы ты вы он она они кто кто-то кто-нибудь кто-либо нибудь то либо люди народ гости все тебе вам мне вдруг вслух громко тихо снова "
                 "опять еще раз только уже".split())
#: «На слово „тревога“», «по команде „танец“» - и что бывает между «скажу» и самим словом: «скажу тебе кодовое слово вечеринка».
_BY = {"на": "слово слове фразу фразе команду сигнал".split(), "по": "слову фразе команде сигналу".split(),
       "при": "слове словах фразе команде".split(), "после": "слова слов фразы команды".split()}
_BEFORE, _NOUNS = frozenset("тебе вам роботу что волшебное кодовое условное секретное заветное такое".split()), frozenset("слово слова фразу команду".split())
#: Где кончается слово и начинается просьба, если она не повелительная: «скажу вечеринка, а ты включаешь музыку».
_THEN, _JOINS = frozenset("ты вы то тогда сразу".split()), frozenset("а и но".split())
#: Не слово, а о чём речь: «скажу что-нибудь», «говорю с гостями», «скажу, куда ехать», «скажу, как меня зовут», «скажет, что она дома».
_VAGUE = re.compile(r"[\w-]+-(?:то|нибудь|либо)|кое-\w+|лишнее|неправду|правду")
_WITH, _WHERE = frozenset("с со о об обо про по".split()), frozenset("куда откуда когда зачем почему сколько".split())
_ASKS = frozenset("как где кто кого кому какой какая какое какие чей".split())
_WHOSE = frozenset("он она оно они его ее их меня мне мой моя мое нас наш".split())
_EMPTY = frozenset("не ни вот уже".split())
#: Слышно, а не слово: «когда услышишь музыку, танцуй». Лай, стук и плач робот и правда ждёт (``later_hear``).
_SOUNDS = ("музык", "песн", "звон", "шум", "голос", "смех", "шаг")
#: Слова, без которых фраза та же: «ну вот, я ушёл» - «я ушла».
_FILLERS = frozenset("ну а и же ка вот так ладно пожалуйста давай я мы".split())
#: Этим отвечают и останавливают: условным словом не бывает.
_TAKEN = frozenset("да нет стоп стой хватит тихо замолчи отмена отмени не надо ага угу ок окей".split())
#: Имя робота он слышит отдельно, в условное слово оно не входит.
_NAMES = frozenset("робот роббокс робокс робби".split())
_PAST = re.compile(r"(?<=..)(?:ел|л|ла|ло|ли)$")
_REMEMBER = re.compile(r"^запомни(?:те)?(?!\w)[\s,:]*", re.IGNORECASE)
#: Условие словами робота (:func:`awaited`).
_SAID, _HEARD = "когда скажешь", "когда услышу"
_SHOWN = re.compile(rf"(?:{_SAID}|{_HEARD}) «(?P<word>[^»]*)»")


class _Clause(NamedTuple):
    """Условие в словах: само слово ``said`` (не назвали - пусто), где условие стоит в тексте, что осталось без него - и скажет ли слово сам
    просящий."""

    said: str
    start: int
    end: int
    rest: List[str]
    mine: bool


def is_spoken(key: str) -> bool:
    return key == SPOKEN or key.startswith(f"{SPOKEN} ")


def awaited(said: str, heard: str = "", told: bool = False) -> Optional[Meeting]:
    """Какое слово ждать по словам условия ``said``; не о слове речь - ``None``. ``told`` - условие пересказала модель; прислала одно слово,
    без «когда я скажу», - условие берём из слов человека ``heard``."""
    clause = _clause(said, told) or (_bare(said, heard) if told else None)
    if clause is None:
        return None
    return Meeting(" ".join([SPOKEN, *_key(clause.said)]), f"{_SAID if clause.mine else _HEARD} «{clause.said}»", again=True)


def waits(text: str) -> bool:
    """Просят ли сделать что-то на слово: «когда я скажу вечеринка, включи музыку». Слова не назвали - спросит тул."""
    clause = _clause(text)
    return clause is not None and asks_more(clause.rest)


def order(text: str) -> Tuple[str, str]:
    """Просьба человека «когда я скажу фас, полай» - условие и дело, словами для тула; чего-то из них нет - пусто."""
    clause = _clause(text)
    what = _REMEMBER.sub("", cut(text, clause.start, clause.end)).strip(" ,.") if clause and clause.said else ""
    if not what:
        return "", ""
    return f"{'когда я скажу' if clause.mine else 'когда кто-нибудь скажет'} «{clause.said}»", what


def without(text: str, key: str = "") -> str:
    """Дело без условия: «включу музыку, когда скажешь „вечеринка“» - «включу музыку»; условия нет - пусто. ``key`` - какое слово: без
    кавычек и запятых видно, где оно кончается: «на слово пароль отвечу отзыв»."""
    most = len(key.split()) - 1
    clause = _clause(text, told=True, most=most) if most > 0 else _clause(text) or _clause(text, told=True)
    return cut(text, clause.start, clause.end) if clause and clause.said else ""


def why_not(key: str) -> str:
    """Почему на такое слово дела не поставить - причина отказа; годится - пусто."""
    words = key.split()[1:]
    if not words:
        return "later_word_which"
    if set(words) <= _TAKEN | _NAMES:
        return "later_word_taken"
    return "later_word_long" if len(words) > MOST_WORDS else ""


def shown(said: str) -> str:
    """Само слово из условия «когда скажешь „вечеринка“» - и из названия дела с ним; о чём-то другом - пусто."""
    found = _SHOWN.match(said)
    return found["word"] if found else ""


def called(key: str, phrase: str) -> bool:
    """Условное ли это слово - вся фраза ``phrase``, без имени робота."""
    words = _key(phrase)
    return is_spoken(key) and bool(words) and _alike(words, key.split()[1:])


def same(one: str, other: str) -> bool:
    """Одно ли это условное слово: «вечеринка» и «вечеринку»."""
    return is_spoken(one) and is_spoken(other) and _alike(one.split()[1:], other.split()[1:])


def _alike(one: Sequence[str], other: Sequence[str]) -> bool:
    return len(one) == len(other) and all(same_word(a, b) or _past(a) == _past(b) != "" for a, b in zip(one, other))


def _past(word: str) -> str:
    """«Ушёл», «ушла», «ушли» - одно слово."""
    stem = _PAST.sub("", word)
    return stem if stem != word else ""


def _key(phrase: str) -> Tuple[str, ...]:
    """Слова фразы без «ну» и «вот»; кроме них ничего нет - как сказано."""
    words = tokens(phrase)
    return tuple(word for word in words if word not in _FILLERS) or words


def _clause(text: str, told: bool = False, most: int = 0) -> Optional[_Clause]:
    """Первое условие со словом: «когда я скажу вечеринка», «на слово тревога». ``most`` - сколько в слове слов, если это известно."""
    text = text or ""
    found = list(_TOKEN.finditer(text))
    words = [_plain(token[0]) for token in found]
    start, verb = next(((at, verb) for at in range(len(words)) for verb in (_verb(words, at, told),) if verb), (0, 0))
    if not verb:
        return None
    at = _word_at(words, verb)
    quoted = _QUOTED.match(text, found[at - 1].end())
    if quoted:
        said, last = quoted["words"], quoted.end()
        end = next((number for number in range(at, len(words)) if found[number].start() >= last), len(words))
    else:
        end = _after(words, at, most) if most > 0 else _ends(words, at, told)
        last = found[max(at, end) - 1].end()
        said = text[found[at].start():last] if at < end else ""
        if not _literal(words[verb], words[verb + 1:at], words[at:end], told):
            return None
    rest = [token[0] for token in (*found[:start], *found[end:])]
    return _Clause(_tidy(said), found[start].start(), last, rest, bool(_SAYS.fullmatch(words[verb]) and _MINE.fullmatch(words[verb])))


def _verb(words: Sequence[str], start: int, told: bool) -> Optional[int]:
    """После какого слова названо условное: «когда я [скажу]», «на [слово]»; не здесь - ``None``."""
    lead, after = words[start], words[start + 1:start + 2]
    if after and after[0] in _BY.get(lead, ()):
        return start + 1
    if lead == "как" and after == ["только"]:
        return _says_at(words, start + 2, told)
    each = lead == "как" and "раз" in words[max(0, start - 2):start]  # «каждый раз, как я говорю»
    return _says_at(words, start + 1, told) if lead in _LEADS or each else None


def _says_at(words: Sequence[str], first: int, told: bool) -> Optional[int]:
    """Где «скажу» после «когда»: между ними - только кто скажет, и не больше одного незнакомого слова, имени. «Когда придёт Маша, скажу» -
    не о слове."""
    at = next((at for at in range(first, min(first + 6, len(words))) if _SAYS.fullmatch(words[at])), None)
    if at is None or not told and _ROBOT_SAYS.fullmatch(words[at]):
        return None
    between = words[first:at]
    other = any(not word[:1].isalpha() or word == "не" or is_coming(word) or is_seen(word) for word in between)
    return None if other or sum(word not in _WHO for word in between) > 1 else at


def _word_at(words: Sequence[str], verb: int) -> int:
    """Где начинается само слово: «скажу [тебе кодовое слово] вечеринка», «скажу[, что] ушёл», «на слово пароль»."""
    at = verb + 1
    if _SAYS.fullmatch(words[verb]):
        while at < len(words) and (words[at] in _BEFORE or words[at] == "," and words[at + 1:at + 2] == ["что"]):
            at += 1
        at += words[at:at + 1] != [] and words[at] in _NOUNS
    return at + (words[at:at + 1] == [":"])


def _ends(words: Sequence[str], at: int, told: bool) -> int:
    """Где слово кончается: знак препинания - или сама просьба: распознавание запятых не ставит. Модель передаёт одно условие."""
    if told:
        return next((number for number in range(at, len(words)) if not words[number][:1].isalnum()), len(words))
    if at < len(words) and asks_at(words, at):  # «когда я скажу волшебное слово включи музыку» - слова не назвали
        return at
    end = clause_end(words, at)
    end = next((number for number in range(at + 1, end) if words[number] in _THEN), end)
    return next((number for number in range(end, at + 1, -1) if words[number - 1] not in _JOINS), min(end, at + 1))


def _after(words: Sequence[str], at: int, most: int) -> int:
    """Где кончаются ``most`` слов, не считая «ну» и «я»."""
    ends = [number + 1 for number in range(at, len(words)) if words[number] not in _FILLERS and words[number][:1].isalnum()]
    return ends[most - 1] if len(ends) >= most else len(words)


def _literal(verb: str, between: Sequence[str], words: Sequence[str], told: bool) -> bool:
    """Само ли это слово, а не о чём речь; ``between`` - что стоит перед ним: «слово», «что». Слова нет - «когда я скажу, включи музыку»; а
    «я говорю включи музыку, а ты спишь» - жалоба."""
    if not words:  # «когда кто-то кричит» - о крике, а не о слове
        return not verb.startswith("крич") and (told or not verb.startswith("говор"))
    if any(map(_VAGUE.fullmatch, words)) or set(words) <= _EMPTY or words[0] in _WHERE:
        return False
    if verb.startswith("говор") and words[0] in _WITH or verb.startswith(("слыш", "услыш")) and _audible(verb, between, words):
        return False
    retells = "что" in between and not _WHOSE.isdisjoint(words) or words[0] in _ASKS and words[1:2] and words[1] in _WHOSE
    return not retells


def _audible(verb: str, between: Sequence[str], words: Sequence[str]) -> bool:
    """Услышать просят звук, а не слово: «услышишь лай», «услышишь, что плачет малыш» - но «услышишь слово „стук“»."""
    return not between and words[0].startswith(_SOUNDS) or _NOUNS.isdisjoint(between) and bool(later_hear.keys([verb, *words]))


def _bare(said: str, heard: str) -> Optional[_Clause]:
    """Модель прислала одно слово, «вечеринка», а человек сказал «когда я скажу вечеринка…»."""
    own, words = _clause(heard), [word for word in tokens(said) if word not in _BEFORE | _NOUNS]
    if own is None or not own.said or not words or not set(words) <= set(tokens(heard)):
        return None
    return own._replace(said=" ".join(words))


def _tidy(said: str) -> str:
    """Слово без лишних знаков и без имени робота."""
    words = said.split()
    while len(words) > 1 and _NAMES.issuperset(tokens(words[0])):
        words = words[1:]
    while len(words) > 1 and _NAMES.issuperset(tokens(words[-1])):
        words = words[:-1]
    return " ".join(words).strip(" .,!?:;—–-")


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


__all__ = ["KEPT_S", "MOST_WORDS", "SPOKEN", "awaited", "called", "is_spoken", "order", "same", "shown", "waits", "why_not", "without"]
