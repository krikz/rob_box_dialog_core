"""Просьба спеть хором: узнать её в реплике и отделить слова о хоре от названия (rob_box_project#5542).

Слово Шифу 23.12.2026: «спой хором инспектор гаджет, он почему-то в этом случае не берет мелодию инспектор гаджета,
хотя она у него точно есть». Ход 16:11:37Z: «спой» увело реплику в живое пение, модель сочинила стишок, подложкой встал
случайный бит, название никто не искал. Хор поёт ноты из библиотеки робота, поэтому просьба о хоре — заказ музыки по
названию (семья ``choir`` в :data:`rob_box_dialog.knowledge.SING_FORMS`), а не выступление.

Решают слова человека, без модели (ADR-0148): слова реплики — :func:`rob_box_dialog.words.name_tokens`, новой
регулярки нет.
"""

from __future__ import annotations

from typing import FrozenSet, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens, without_forms

_VOICE_COUNTS: Tuple[str, ...] = (
    "разные голоса", "голоса", "несколько голосов", "много голосов", "два голоса", "три голоса", "четыре голоса",
    "пять голосов", "шесть голосов")
#: Хор как способ спеть («спой хором», «на голоса», «а капелла»). Длинные формы раньше коротких: уходят целиком.
CHOIR_WAYS: Tuple[str, ...] = (
    "в хоровом исполнении", "в хоровой версии", "большим хором", "мужским хором", "женским хором", "детским хором",
    "целым хором", "всем хором", *(f"{lead} {count}" for lead in ("на", "в") for count in _VOICE_COUNTS),
    "а капелла", "а капеллу", "а капельно", "акапелла", "акапеллу", "акапельно", "капеллой", "многоголосно",
    "многоголосьем", "хорово", "хором")
#: Хор как то, что просят: «давай хор», «спой хоровую версию калинки».
CHOIR_THINGS: Tuple[str, ...] = (
    "хоровую версию", "хоровое исполнение", "хоровую", "хоровое", "хоровой", "капелла", "капеллу", "хор")
CHOIR_FORMS: Tuple[str, ...] = CHOIR_WAYS + CHOIR_THINGS

#: Глаголы пения: за ними идёт название, каким бы оно ни было («спой расцветали яблони и груши хором»).
CHOIR_SING_VERBS: Tuple[str, ...] = (
    "спой", "спойте", "спеть", "споем", "споешь", "споете", "пой", "пойте", "запой", "запойте", "запевай", "затяни",
    "напой", "напойте", "пропой", "исполни", "исполните", "исполнить", "разложи", "разложите", "грянь")
#: Слова нужды: просьба, если дальше не рассказ («надо было детям петь хором» — не просьба).
CHOIR_WISH_WORDS: Tuple[str, ...] = (
    "надо", "нужно", "нужен", "хочу", "хотим", "хочется", "жду", "ждем", "еще", "дай", "дайте")
CHOIR_ASK_VERBS: FrozenSet[str] = frozenset(
    (*kn.BEATBOX_ASK_VERBS, *kn.CREATURE_SPEAK_VERBS, *CHOIR_SING_VERBS, *CHOIR_WISH_WORDS, "повтори", "повторите"))
#: Заказ новой песни («сочини песню хором», «сгенерируй хор») — путь генерации: нот у такой песни нет.
CHOIR_MAKE_STEMS: Tuple[str, ...] = ("сгенер", "сочин", "напиш", "придум", "созда", "суно")
#: Слово прямо перед хором, с которым он — тема, а не просьба: «расскажи про хор», «песня для хора».
CHOIR_NOT_ASKED_AFTER: Tuple[str, ...] = (*kn.BEATBOX_NOT_ASKED_AFTER, "для")
#: Хор назван, а не попрошен: «это хор». «Спой это хором» — просьба, поэтому слово мешает только :data:`CHOIR_THINGS`.
CHOIR_NAMED_AFTER: Tuple[str, ...] = ("это",)
#: Остановка: «хватит петь хором», «хор выключи».
CHOIR_STOPS: Tuple[str, ...] = (
    "хватит", "без", "выключи", "выруби", "останови", "прекрати", "убери", "довольно", "достаточно", "стоп")
#: Отказ ищется в стольких словах от хора: дальше стоит название или другая просьба.
CHOIR_NEAR_WORDS = 3
#: Реплика без глагола просьбы («а теперь хором», «робот, хором инспектор гаджет») — не длиннее.
CHOIR_BARE_WORDS_MAX = 5
#: Обращение и слова-связки в начале реплики: в счёт короткой реплики и в название не идут.
CHOIR_CALL_WORDS: FrozenSet[str] = frozenset((*kn.ADDRESS_FILLER_WORDS, *kn.MUSIC_ADDRESS_WORDS, "и", "ка", "же"))
#: Слова просьбы перед названием: «спой нам, пожалуйста, песню калинка».
CHOIR_NAME_LEADS: FrozenSet[str] = CHOIR_CALL_WORDS | CHOIR_ASK_VERBS | frozenset((
    "мне", "нам", "всем", "нас", "меня", "ты", "вы", "пожалуйста", "теперь", "сейчас", "можешь", "можете", "можно",
    "умеешь", "сможешь", "чтобы", "чтоб", "спел", "спела", "петь", "попробуй", "попробуйте", "снова", "опять", "раз",
    "то", "тоже", "самое", "саму", "самую", "его", "ее", "их", "эту", "этот", "тут", "вместе", "со", "мной", "нами",
    "песню", "песенку", "песни", "мелодию", "мелодии", "тему", "темы", "музыку", "музыки", "композицию", "композиции",
    "версию", "вариант", "под", "названием", "из", "что", "чего", "нибудь", "какую", "какое", "любую", "любое",
    "нет", "стоп", "ладно", "хорошо", "отлично", "окей", "привет"))
#: Хвосты слова через дефис, которые распознаватель пишет и отдельно: «что-нибудь», «что-то», «спой-ка».
CHOIR_HYPHEN_TAILS: FrozenSet[str] = frozenset((*kn.CREATURE_INDEFINITE_TAILS, "то", "ка"))
#: Слова просьбы после названия: «калинку хором спой, пожалуйста».
CHOIR_NAME_TAILS: FrozenSet[str] = (
    frozenset((*CHOIR_SING_VERBS, *kn.MUSIC_ADDRESS_WORDS)) | frozenset((
        "пожалуйста", "давай", "мне", "нам", "сейчас", "теперь", "а", "ну", "и", "можешь", "сможешь")))
#: Рассказ, а не просьба: о ком и что говорят.
CHOIR_TOLD_WORDS: FrozenSet[str] = frozenset((
    "мы", "они", "я", "он", "она", "вы", "все", "дети", "люди",
    "поет", "поют", "поешь", "поете", "пел", "пела", "пели", "спел", "спела", "спели"))
CHOIR_TOLD_ENDINGS: Tuple[str, ...] = ("л", "ла", "ло", "ли")
CHOIR_TOLD_MIN_CHARS = 4
#: «Хор Турецкого», «хор мальчиков»: имя коллектива, а не способ спеть.
CHOIR_ENSEMBLE_ENDINGS: Tuple[str, ...] = ("ого", "его", "ова", "ева", "ов", "ев", "ой", "ых", "их", "армии")

_FORM_TOKENS = tuple(tuple(form.split()) for form in CHOIR_FORMS)
_THING_TOKENS = frozenset(tuple(form.split()) for form in CHOIR_THINGS)


def choir_asked(text: str) -> bool:
    """Реплика просит спеть хором.

    Просьба — глагол из :data:`CHOIR_ASK_VERBS` до слов о хоре («спой хором калинку», «спой калинку на голоса») или
    сразу за ними («хором спой калинку»); короткая реплика без глагола («а теперь хором»). Не просьба: отказ и стоп
    («не пой хором», «хор выключи»), тема («расскажи про хор»), вопрос («как петь хором»), рассказ («мы пели хором»),
    имя коллектива («включи хор Турецкого»), заказ новой песни («сочини песню и спой хором» — её нот в библиотеке нет).
    """
    tokens = name_tokens(text or "")
    spot = _choir_spot(tokens)
    if spot is None or any(token.startswith(CHOIR_MAKE_STEMS) for token in tokens):
        return False
    before, form, after = tokens[:spot[0]], tokens[spot[0]:spot[1]], tokens[spot[1]:]
    if _spoken_of(before, form) or _ensemble_named(before, form, after):
        return False
    said = _said_before(before)
    return _asked_bare(before, form, after) if said is None else said


def without_choir(text: str) -> str:
    """Реплика без слов о хоре — то, где ищут название: «спой хором калинку» → «спой калинку»."""
    return " ".join(without_forms(text, CHOIR_FORMS)[0].split())


def choir_name(text: str) -> str:
    """Название в просьбе о хоре, без слов просьбы: «робот, спой нам хором песню калинка» → «калинка»; названия в
    реплике нет («а теперь хором», «спой что-нибудь хором») — пустая строка."""
    words = [part for token in name_tokens(without_choir(text)) for part in _hyphen_parts(token)]
    while words and words[0] in CHOIR_NAME_LEADS:
        words.pop(0)
    while words and words[-1] in CHOIR_NAME_TAILS:
        words.pop()
    return " ".join(words)


def _hyphen_parts(token: str) -> Tuple[str, ...]:
    """Слово с частицей через дефис — двумя словами (:data:`CHOIR_HYPHEN_TAILS`); «из-за» остаётся целым."""
    head, _, tail = token.partition("-")
    return (head, tail) if tail in CHOIR_HYPHEN_TAILS else (token,)


def _choir_spot(tokens: Sequence[str]) -> Optional[Tuple[int, int]]:
    """Где в реплике слова о хоре: первое и следующее за последним; хора нет — ``None``."""
    for first in range(len(tokens)):
        for form in _FORM_TOKENS:
            if tuple(tokens[first:first + len(form)]) == form:
                return first, first + len(form)
    return None


def _spoken_of(before: Sequence[str], form: Sequence[str]) -> bool:
    """О хоре говорят, а не просят спеть: «расскажи про хор», «это хор»."""
    if not before:
        return False
    named = tuple(form) in _THING_TOKENS and before[-1] in CHOIR_NAMED_AFTER
    return named or before[-1] in CHOIR_NOT_ASKED_AFTER


def _said_before(before: Sequence[str]) -> Optional[bool]:
    """Что сказано до слов о хоре: ``True`` — просьба, ``False`` — отказ или стоп, ``None`` — ни того ни другого.
    Ближнее слово решает: «стоп, спой хором» — просьба, «спой калинку, не хором» — отказ."""
    for at in range(len(before) - 1, -1, -1):
        word, near = before[at], len(before) - at <= CHOIR_NEAR_WORDS
        if word in CHOIR_ASK_VERBS:
            if at and before[at - 1] == "не":
                return False
            if word not in CHOIR_WISH_WORDS or not _told(before[at + 1:]):
                return True
        elif near and (word in CHOIR_STOPS or (word == "не" and at == len(before) - 1)):
            return False
    return None


def _asked_bare(before: Sequence[str], form: Sequence[str], after: Sequence[str]) -> bool:
    """Глагола просьбы до хора нет: просьба — глагол сразу за хором или короткая реплика о том, как спеть. «Классный
    хор» — похвала: хор без глагола просят только одним словом («Робот, хор!»)."""
    if _told(before) or _asks_question(before) or _refused_after(after) or set(after) & CHOIR_TOLD_WORDS:
        return False
    if set(after[:CHOIR_NEAR_WORDS]) & CHOIR_ASK_VERBS:
        return True
    lead = [word for word in before if word not in CHOIR_CALL_WORDS]
    if tuple(form) in _THING_TOKENS:
        return not after and len(lead) <= 1 and not (lead and lead[-1].endswith(kn.INTRO_ADJECTIVE_ENDINGS))
    return len(lead) + len(form) + len(after) <= CHOIR_BARE_WORDS_MAX


def _refused_after(after: Sequence[str]) -> bool:
    """Отказ за словами о хоре: «хором не надо», «хор выключи». «Хором не слышны в саду» — название."""
    near = after[:CHOIR_NEAR_WORDS]
    if set(near) & set(CHOIR_STOPS):
        return True
    return any(word == "не" and (at + 1 == len(after) or after[at + 1] in CHOIR_ASK_VERBS)
               for at, word in enumerate(near))


def _asks_question(words: Sequence[str]) -> bool:
    """Есть вопросительное слово: «как петь хором», «что такое хор». «Что нибудь» — не вопрос."""
    tails = (*words[1:], "")
    return any(word in kn.QUESTION_LEADS and tail not in kn.CREATURE_INDEFINITE_TAILS
               for word, tail in zip(words, tails))


def _told(words: Sequence[str]) -> bool:
    """Рассказ: подлежащее или прошедшее время («мы пели», «надо было»); «хочу, чтобы ты спел» — желание."""
    if set(words) & {"чтобы", "чтоб"}:
        return False
    return any(word in CHOIR_TOLD_WORDS or (len(word) >= CHOIR_TOLD_MIN_CHARS and word.endswith(CHOIR_TOLD_ENDINGS))
               for word in words)


def _ensemble_named(before: Sequence[str], form: Sequence[str], after: Sequence[str]) -> bool:
    """Назван коллектив: «включи хор Турецкого». «Спой хор …» — просьба роботу, как бы ни кончалось название."""
    if tuple(form) != ("хор",) or not after or set(before) & set(CHOIR_SING_VERBS):
        return False
    return after[0].endswith(CHOIR_ENSEMBLE_ENDINGS)
