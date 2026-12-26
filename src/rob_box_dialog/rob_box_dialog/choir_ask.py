"""Просьба спеть хором: узнать её в реплике и отделить слова о хоре от названия (rob_box_project#5542).

Слово Шифу 23.12.2026: «спой хором инспектор гаджет, он почему-то в этом случае не берет мелодию инспектор гаджета,
хотя она у него точно есть». Ход 16:11:37Z: «спой» увело реплику в живое пение, модель сочинила стишок, подложкой встал
случайный бит, название никто не искал. Хор поёт ноты из библиотеки робота, поэтому просьба о хоре — заказ музыки по
названию (семья ``choir`` в :data:`rob_box_dialog.knowledge.SING_FORMS`), а не выступление.

Песни может ещё не быть: «придумай и спой песню хором» (24.12.2026 12:52:44Z), «спой хором приглашение на день рождения».
Тогда слова и мелодию сочиняет робот: новую ли песню просят, о чём она и на какой мотив — :func:`choir_new`,
:func:`choir_topic`, :func:`choir_tune`.

Решают слова человека, без модели (ADR-0148): слова реплики — :func:`rob_box_dialog.words.name_tokens`, новой
регулярки нет.
"""

from __future__ import annotations

from typing import AbstractSet, FrozenSet, List, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.beast_ask import BEAST_SING_VERBS, beast_singer, without_beast
from rob_box_dialog.chimera_ask import WISH_LEADS, chimera_spot, without_chimera
from rob_box_dialog.rap_ask import CREW_FORMS, RAP_VERBS, RAP_WORDS, crew_rap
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
    "спой", "спойте", "спей", "спеть", "споем", "споешь", "споете", "пой", "пойте", "запой", "запойте", "запевай", "затяни",
    "напой", "напойте", "пропой", "исполни", "исполните", "исполнить", "разложи", "разложите", "грянь")
#: Глаголы чтения: «зачитай это хором» — читать, а не петь.
CHOIR_READ_VERBS: FrozenSet[str] = frozenset((
    "зачитай", "зачитайте", "зачитать", "прочитай", "прочитайте", "прочитать", "читай", "читайте", "прочти", "зачти",
    "почитай", "почитайте"))
#: Слова нужды.
CHOIR_WISH_WORDS: Tuple[str, ...] = (
    "надо", "нужно", "нужен", "хочу", "хотим", "хочется", "жду", "ждем", "еще", "дай", "дайте")
#: Глаголы сочинения: «сочини песню и спой хором». Слова и мелодию такой песни робот сочиняет сам.
CHOIR_COMPOSE_VERBS: Tuple[str, ...] = (
    "сочини", "сочините", "сочинить", "сочинишь", "сочиняй", "сочиняйте", "сочиним", "придумай", "придумайте",
    "придумать", "придумаешь", "придумывай", "придумаем", "напиши", "напишите", "написать", "напишешь", "создай",
    "создайте", "создать")
CHOIR_ASK_VERBS: FrozenSet[str] = frozenset((
    *kn.BEATBOX_ASK_VERBS, *kn.CREATURE_SPEAK_VERBS, *CHOIR_SING_VERBS, *CHOIR_WISH_WORDS, *CHOIR_COMPOSE_VERBS,
    "повтори", "повторите"))
#: Заказ генерации («сгенерируй песню хором») — трек от Suno, а не хор робота.
CHOIR_MAKE_STEMS: Tuple[str, ...] = ("сгенер", "суно")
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
#: Обращение и слова-связки по краям реплики: в счёт короткой реплики и в название не идут.
CHOIR_CALL_WORDS: FrozenSet[str] = frozenset((
    *kn.ADDRESS_FILLER_WORDS, *kn.MUSIC_ADDRESS_WORDS, "и", "ка", "же", "итак"))
#: Слова просьбы перед названием: «спой нам, пожалуйста, песню калинка».
CHOIR_NAME_LEADS: FrozenSet[str] = CHOIR_CALL_WORDS | CHOIR_ASK_VERBS | frozenset((
    "мне", "нам", "всем", "нас", "меня", "ты", "вы", "пожалуйста", "теперь", "сейчас", "можешь", "можете", "можно",
    "умеешь", "сможешь", "чтобы", "чтоб", "спел", "спела", "петь", "попробуй", "попробуйте", "снова", "опять", "раз",
    "то", "тоже", "самое", "саму", "самую", "его", "ее", "их", "эту", "этот", "тут", "вместе", "со", "мной", "нами",
    "песню", "песенку", "песни", "мелодию", "мелодии", "тему", "темы", "музыку", "музыки", "композицию", "композиции",
    "версию", "вариант", "под", "названием", "из", "что", "чего", "нибудь", "какую", "какое", "любую", "любое",
    "нет", "стоп", "ладно", "хорошо", "отлично", "окей", "привет", "спасибо"))
#: Хвосты слова через дефис, которые распознаватель пишет и отдельно: «что-нибудь», «что-то», «спой-ка».
CHOIR_HYPHEN_TAILS: FrozenSet[str] = frozenset((*kn.CREATURE_INDEFINITE_TAILS, "то", "ка"))
#: Слова просьбы после названия: «калинку хором спой, пожалуйста».
CHOIR_NAME_TAILS: FrozenSet[str] = (
    frozenset((*CHOIR_SING_VERBS, *kn.MUSIC_ADDRESS_WORDS)) | frozenset((
        "пожалуйста", "давай", "мне", "нам", "сейчас", "теперь", "а", "ну", "и", "же", "можешь", "сможешь")))
#: Глаголы напоминания — о просьбе или о своей же песне: «я просил тебя спеть … хором», «… песню, которую ты сочинил».
CHOIR_REMIND_VERBS: FrozenSet[str] = frozenset((
    "просил", "просила", "просили", "прошу", "попросил", "попросила", "попросили", "говорил", "говорила", "сказал",
    "сказала", "хотел", "хотела", "хотели", "сочинил", "сочинила", "придумал", "придумала", "написал", "написала",
    "спели"))
#: Слова напоминания. Одни они, с глаголом среди них, — названия нет; «я и ты» — название.
CHOIR_REMIND_WORDS: FrozenSet[str] = CHOIR_NAME_LEADS | CHOIR_REMIND_VERBS | frozenset((
    "я", "мы", "тебя", "вас", "которую", "сам", "сама", "только"))
#: Дальше стольких слов глагол пения — уже слово названия.
CHOIR_REMIND_WORDS_MAX = 6
#: Новая песня без глагола сочинения: «спой хором свою песню», «… собственного сочинения».
CHOIR_NEW_FORMS: Tuple[str, ...] = (
    *(f"{whose} {thing}" for whose in ("новую", "свою", "собственную") for thing in ("песню", "песенку")),
    *(f"{whose} сочинения" for whose in ("своего собственного", "собственного", "своего")),
    *(f"что нибудь {what}" for what in ("новое", "свое")))
#: Слова о самой новой песне: в тему не идут.
CHOIR_SONG_WORDS: FrozenSet[str] = frozenset((
    "его", "ее", "их", "эту", "песню", "песенку", "которую", "сам", "сама", "новую", "новые", "свою", "свои", "слова",
    "текст", "потом", "затем", "всем", "вместе"))
#: Тема из одних коротких слов — обрывок распознавания: «робот с придумай песню».
CHOIR_TOPIC_MIN_CHARS = 3
#: Слова, которые говорят людям, а не название: «приглашение на день рождения», «поздравление для Вани».
CHOIR_WORDS_TO_PEOPLE: FrozenSet[str] = frozenset((
    "приглашение", "приглашения", "поздравление", "поздравления", "пожелание", "пожелания", "признание", "приветствие",
    "благодарность", "извинение", "извинения", "объявление", "послание", "рекламу", "тост", "здравицу", "кричалку",
    "речевку", "частушку", "частушки", "стих", "стихи", "стишок"))
#: О чём или для кого песня: «про кота», «о дружбе», «колыбельную для Вани».
CHOIR_ABOUT_WORDS: FrozenSet[str] = frozenset(("про", "о", "об", "обо", "для"))
#: Новые слова на известную мелодию: «приглашение на мотив калинки», «… под доктор дре стил». Длинные раньше коротких.
CHOIR_TUNE_JOINS: Tuple[str, ...] = (
    *(f"{lead} {thing}" for thing in ("мотив", "мелодию", "музыку") for lead in ("на", "под")), "под песню", "под")
#: «Под» без песни: «приглашение на ёлку под новый год», «тост под шашлык».
CHOIR_UNDER_NOT_A_TUNE: FrozenSet[str] = frozenset((
    "новый", "старый", "рождество", "праздник", "утро", "вечер", "ночь", "конец", "завязку", "пиво", "водку", "вино",
    "шампанское", "шашлык", "шашлыки", "закуску", "гитару", "баян", "рояль", "пианино", "барабаны", "бит", "минус"))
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
#: Глагол пения в любом виде, каким просят: «хочу, чтобы ты спел калинку», «можешь петь хором».
_SUNG_VERBS = frozenset((*CHOIR_SING_VERBS, "спел", "спела", "петь"))
#: С этими глаголами Химера — тоже хор: поёт ею он («спой химерой калинку», «пусть химера споёт катюшу»).
_CHIMERA_SINGS = _SUNG_VERBS | BEAST_SING_VERBS | {"споет"}
#: Края темы новой песни. «Под» остаётся: «сочини песню под калинку» называет мелодию (:func:`choir_tune`).
_TOPIC_LEADS = (CHOIR_NAME_LEADS | CHOIR_SONG_WORDS) - {"под"}
_TOPIC_TAILS = CHOIR_NAME_TAILS | CHOIR_SONG_WORDS
#: С этих слов тема начинается и после названия: «катюшу про наш отряд», «доктор дре стил приглашение на ёлку».
_TOPIC_HEADS = CHOIR_WORDS_TO_PEOPLE | {"про"}
_JOIN_TOKENS = tuple(tuple(join.split()) for join in CHOIR_TUNE_JOINS)
#: Кого зовут вместе с кем-то ещё: «робот и Игорёк, спойте …», «ты и Маша, спойте …».
_CALLED = frozenset((*kn.MUSIC_ADDRESS_WORDS, "ты"))
#: Просьба, если дальше не рассказ: «надо было детям петь хором», «напиши в чат, что мы поём хором».
_ASKED_UNLESS_TOLD = frozenset((*CHOIR_WISH_WORDS, *CHOIR_COMPOSE_VERBS))


def choir_asked(text: str) -> bool:
    """Реплика просит спеть хором.

    Просьба — глагол из :data:`CHOIR_ASK_VERBS` до слов о хоре («спой хором калинку», «сочини песню и спой хором») или
    сразу за ними («хором спой калинку»); короткая реплика без глагола («а теперь хором»). Не просьба: отказ и стоп
    («не пой хором», «хор выключи»), тема («расскажи про хор»), вопрос («как петь хором»), рассказ («мы пели хором»),
    имя коллектива («включи хор Турецкого»), заказ трека («сгенерируй песню хором»). Мелодию голосом зверя («спой
    калинку аллигатором», :mod:`.beast_ask`) поёт тоже хор: он подпевает; рэп толпой (:func:`.rap_ask.crew_rap`)
    читает он же. «Спой химерой калинку» — тоже он: пение Химеры и есть хор (:mod:`.chimera_ask`).
    """
    tokens = name_tokens(text or "")
    if any(token.startswith(CHOIR_MAKE_STEMS) for token in tokens):
        return False
    if beast_singer(text) or crew_rap(text):
        return True
    spot = _choir_spot(tokens)
    if spot is None:
        return False
    before, form, after = tokens[:spot[0]], tokens[spot[0]:spot[1]], tokens[spot[1]:]
    if _spoken_of(before, form) or _ensemble_named(before, form, after):
        return False
    if form[0] in WISH_LEADS:  # «пусть химера споёт калинку»
        return True
    said = _said_before(before)
    return _asked_bare(before, form, after) if said is None else said


def without_choir(text: str) -> str:
    """Реплика без слов о хоре, о Химере и о звере, который поёт, — то, где ищут название: «спой хором калинку» →
    «спой калинку»."""
    crew = CREW_FORMS if crew_rap(text) else ()
    return " ".join(without_forms(without_beast(without_chimera(text)), CHOIR_FORMS + crew)[0].split())


def choir_rap(text: str) -> bool:
    """Хором просят читать, а не петь: «зачитай рэпчик хором», «рэп про енота толпой», «прочитай это хором». Читают по
    строчке голоса хора (``rob_box_music.arrange.rap_crew``); «спой это хором» после рэпа — песня."""
    read = set(name_tokens(text or "")) & (RAP_WORDS | RAP_VERBS | CHOIR_READ_VERBS)
    return bool(read) and not beast_singer(text) and choir_asked(text)


def choir_name(text: str) -> str:
    """Название в просьбе о хоре, без слов просьбы: «робот, спой нам хором песню калинка» → «калинка»; у новой песни
    (:func:`choir_new`) — её тема. Названия в реплике нет («а теперь хором», «спой что-нибудь хором») — пустая строка."""
    topic = choir_new(text)
    if topic is not None:
        return topic
    words = _plain_words(text)
    asked = next((at for at, word in enumerate(words[:CHOIR_REMIND_WORDS_MAX]) if word in _SUNG_VERBS), None)
    if asked is not None and _only_asks(words[:asked], words[asked + 1:]):
        words = words[asked + 1:]
    return _named(_trimmed(words, CHOIR_NAME_LEADS, CHOIR_NAME_TAILS))


def choir_new(text: str) -> Optional[str]:
    """О чём новая песня, которую просят сочинить и спеть хором: «сочини песню про кота и спой хором» → «про кота»; тема
    не названа — пустая строка. Просят готовую песню («спой хором новую песню Земфиры») — ``None``."""
    words = _plain_words(text)
    for at, word in enumerate(words):
        if word in CHOIR_COMPOSE_VERBS and words[max(at - 1, 0)] != "не":
            return _topic(words[at + 1:]) or ("" if _called(words[:at]) else _topic(words[:at]))
    rest, new = without_forms(" ".join(words), CHOIR_NEW_FORMS)
    topic = _topic(rest.split())
    return topic if new and (not topic or choir_topic(topic)) else None


def choir_topic(name: str) -> bool:
    """Названа тема, а не песня: «приглашение на день рождения», «про кота», «балладу о дружбе»."""
    words = name.split()
    return bool(set(words[:1]) & CHOIR_WORDS_TO_PEOPLE or set(words[:2]) & CHOIR_ABOUT_WORDS)


def choir_story(topic: str) -> bool:
    """Тема рассказана: «а мы пойдём с ребятами отмечать», «как мы едем на кухню». Глагол движения в ней — о людях, а
    не команда роботу."""
    return bool(set(topic.split()) & CHOIR_TOLD_WORDS)


def choir_tune(name: str, new: bool = False) -> Optional[Tuple[str, str]]:
    """Новые слова на известную мелодию: ``(о чём, название песни)``. «Приглашение на ёлку под доктор дре стил» →
    («приглашение на ёлку», «доктор дре стил»), «катюшу про наш отряд» → («про наш отряд», «катюшу»); мелодия не
    названа — ``None``. Голое «под» называет её, если песня новая (``new``) или до него тема (:func:`choir_topic`):
    «подмосковные вечера под гитару», «тост под шашлык» — не о мелодии."""
    words = name.split()
    about, join, song = _split_join(words)
    head = next((at for at, word in enumerate(song or words) if at and word in _TOPIC_HEADS), None)
    if song and not about and head:  # «на мотив калинки про наш отряд»
        about, song = song[head:], song[:head]
    elif not song and head:
        about, song = words[head:], words[:head]
    if join == ("под",) and not (new or choir_topic(" ".join(about))) or set(song[:1]) & CHOIR_UNDER_NOT_A_TUNE:
        return None
    tune = _trimmed(song, CHOIR_NAME_LEADS, CHOIR_NAME_TAILS)
    return (" ".join(about), tune) if tune else None


def _plain_words(text: str) -> List[str]:
    """Слова реплики без слов о хоре; частица через дефис — отдельным словом."""
    return [part for token in name_tokens(without_choir(text)) for part in _hyphen_parts(token)]


def _trimmed(words: Sequence[str], leads: AbstractSet[str], tails: AbstractSet[str]) -> str:
    """Слова без ``leads`` в начале и ``tails`` в конце."""
    first, last = 0, len(words)
    while first < last and words[first] in leads:
        first += 1
    while last > first and words[last - 1] in tails:
        last -= 1
    return " ".join(words[first:last])


def _called(words: Sequence[str]) -> bool:
    """Зовут робота и ещё кого-то: «робот и Игорёк, …», «ты и Маша, …». Чужое имя — не название."""
    return any(word in _CALLED and "и" in words[max(at - 1, 0):at + 2] for at, word in enumerate(words))


def _only_asks(before: Sequence[str], after: Sequence[str]) -> bool:
    """До глагола пения названия нет: одно напоминание («я просил тебя спеть …») или зов, а название — после него."""
    return set(before) <= CHOIR_REMIND_WORDS or (
        _called(before) and bool(_trimmed(after, CHOIR_NAME_LEADS, CHOIR_NAME_TAILS)))


def _named(name: str) -> str:
    """Название или тема; одно напоминание («я просил тебя») — пусто."""
    words = set(name.split())
    return "" if words <= CHOIR_REMIND_WORDS and words & CHOIR_REMIND_VERBS else name


def _topic(words: Sequence[str]) -> str:
    """Тема новой песни: слова без просьбы её спеть («про кота и спой её для мамы» → «про кота для мамы»)."""
    sung = next((at for at, word in enumerate(words) if word in CHOIR_SING_VERBS), len(words))
    about = _trimmed(words[:sung], _TOPIC_LEADS, _TOPIC_TAILS)
    rest = _trimmed(words[sung + 1:], _TOPIC_LEADS, _TOPIC_TAILS)
    topic = _named(" ".join(filter(None, (about, rest))))
    return topic if any(len(word) >= CHOIR_TOPIC_MIN_CHARS for word in topic.split()) else ""


def _split_join(words: Sequence[str]) -> Tuple[Sequence[str], Tuple[str, ...], Sequence[str]]:
    """Слова до последней связки :data:`CHOIR_TUNE_JOINS`, сама связка и слова после неё; связки нет — все три пустые."""
    for at in range(len(words) - 2, -1, -1):
        for join in _JOIN_TOKENS:
            if tuple(words[at:at + len(join)]) == join and len(words) > at + len(join):
                return words[:at], join, words[at + len(join):]
    return (), (), ()


def _hyphen_parts(token: str) -> Tuple[str, ...]:
    """Слово с частицей через дефис — двумя словами (:data:`CHOIR_HYPHEN_TAILS`); «из-за» остаётся целым."""
    head, _, tail = token.partition("-")
    return (head, tail) if tail in CHOIR_HYPHEN_TAILS else (token,)


def _choir_spot(tokens: Sequence[str]) -> Optional[Tuple[int, int]]:
    """Где в реплике слова о хоре: первое и следующее за последним; хора нет — слова о Химере, которую просят спеть,
    а нет и их — ``None``."""
    for first in range(len(tokens)):
        for form in _FORM_TOKENS:
            if tuple(tokens[first:first + len(form)]) == form:
                return first, first + len(form)
    return chimera_spot(tokens) if set(tokens) & _CHIMERA_SINGS else None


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
            if word not in _ASKED_UNLESS_TOLD or not _told(before[at + 1:]):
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
    lead, tail = ([word for word in words if word not in CHOIR_CALL_WORDS] for words in (before, after))
    if tuple(form) in _THING_TOKENS:
        return not after and len(lead) <= 1 and not (lead and lead[-1].endswith(kn.INTRO_ADJECTIVE_ENDINGS))
    return len(lead) + len(form) + len(tail) <= CHOIR_BARE_WORDS_MAX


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
