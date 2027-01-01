"""Просьба о деле на потом (``later``, ADR-0182): вызов тула модели → что поставить, показать, перенести или отменить.

Время из слов модели считает код (``when``): неясное не угадывается, лишние слова («через час после обеда») значат, что код его
не понял. Вместо времени бывает встреча: «когда придёт Маша» (``later_meet``) - или событие: «когда увидишь кошку» (``later_events``).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, FrozenSet, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rob_box_dialog import later_events, later_manner, later_meet, later_pass, later_spoken
from rob_box_dialog.later_deed import ACT, REMIND, TIMER, Deed
from rob_box_dialog.later_meet import Meeting
from rob_box_dialog.waypoint_names import same_word, tokens
from rob_box_dialog.when import DAY, MINUTE, Moment, Phrase, by_name, day_said, moment, names_day, spans, without_term
from rob_box_dialog.words import has_form, has_word

LIST, CANCEL, MOVE = "list", "cancel", "move"
#: Чаще не повторяет, с.
EVERY_MIN_S = MINUTE
#: Слова вокруг срока, которые его не меняют: «ровно в семь», «где-то через час».
_AROUND = frozenset("ровно примерно где то около уже потом раз в и по часа время".split())
#: Какой час обычен для части дня: «завтра утром» - в девять утра, «вечером» - в семь.
_PART_HOURS: Mapping[str, int] = {"утр": 9, "дн": 2, "вечер": 7}
#: «за пять минут до полуночи», «за час до обеда».
_BEFORE = re.compile(r"за (?P<span>.+?) до (?P<at>.+)", re.IGNORECASE)
#: Когда люди не спят, и час для срока в днях, названного ночью.
_DAY_HOURS, _MORNING = (8, 22), 10
_SMALL = frozenset("про о об обо насчет для на под в во с к по и мне меня нам нас".split())
_ALL = frozenset("все всех".split())
#: Чем человек называет вид дела, а не само дело: «отмени таймер», «отмени напоминание про врача».
#: «Отмени будильник» - вид «будильник», а не всякое напоминание: рядом «передай Маше…» робот спрашивал «О каком речь?» (№41, 28.12.2026).
WAKE_KIND = "wake"
_KIND_NAMES: Mapping[str, str] = {"таймер": TIMER, "напоминание": REMIND, "напоминалка": REMIND, "будильник": WAKE_KIND}
#: «Разбуди меня»: что говорит будильник, какими словами его просят и отменяют; ``TIME_OUT`` - «таймер на восемь вечера».
WAKE_UP, TIME_OUT, _WAKE, _ME = "пора вставать", "время вышло", "разбуд", frozenset("меня нас нам мне пожалуйста".split())
_WAKING, _HEARD_ME = (_WAKE, "будит", "побудк"), re.compile(r"(?<!\w)разбуд\w* (?:меня|нас)(?!\w)")
#: Сдвинуть срок, а не назвать новый: «добавь пять минут», «отложи на полчаса», «на час раньше».
_LONGER = ("ещё", "еще", "добав", "прибав", "накин", "продл", "позже", "попозже", "отлож", "отодвин", "плюс")
_SOONER = ("раньше", "пораньше", "убав", "сократ", "минус")
_ENOUGH = ("хватит", "перестан", "прекрат", "довольно", "больше не")
#: Условие, а не срок.
_EVENT = ("когда", "как только", "если", "как", "пока", "едва")
#: Срок понят или не назван - просьбу без дела переспросят о деле, а не о сроке.
_HEARD_ALL = frozenset(("", "later_no_time", "later_no_hour"))


class Order(NamedTuple):
    """Просьба после разбора: ``when`` - срок, ``text`` - что, ``promise`` - то же от первого лица, ``every`` - снять всё,
    ``shift`` - на сколько секунд сдвинуть прежний срок (0 - срок назван заново), ``hour`` - слова срока, если назвали только час: день
    и повтор у дела остаются прежними (:func:`hour_on`), ``enough`` - сказали «хватит»: речь о том, что повторяется.

    ``meet`` - вместо срока встреча, ``since`` - не раньше этого времени («завтра, когда придёт Степаныч»); у ``remind`` тогда
    ``promise`` - что робот делает со словами («передам», «напомню»), пустой ``text`` - только сказать, что человек пришёл, ``mine`` -
    сказать не ему, а просящему, ``own`` - слова просящего о себе («я задержусь»)."""

    do: str
    when: Optional[Moment] = None
    text: str = ""
    promise: str = ""
    every: bool = False
    shift: int = 0
    hour: str = ""
    enough: bool = False
    meet: Optional[Meeting] = None
    since: Optional[datetime] = None
    mine: bool = False
    own: str = ""
    manner: str = ""


def order_of(args: Mapping[str, Any], now: datetime, heard: str = "") -> Tuple[Optional[Order], str]:
    """Вызов тула - просьба или причина, почему её не понять (ключ ``later.refused.*``). ``heard`` - слова человека: что
    отменить, решают они."""
    do, said, text = str(args.get("do") or ""), str(args.get("when") or "").strip(" ."), _clean(args.get("what"))
    rule = later_manner.from_call(heard, args)
    if rule is not None:
        said = later_meet.meeting(rule.when)
        meeting = Meeting(rule.whom, said.said if said else rule.when, again=True)
        return Order(do, text=f"говори {rule.mode}", promise=f"буду отвечать {rule.mode}", meet=meeting, manner=rule.mode), ""
    if do == LIST:
        return Order(LIST), ""
    if do == CANCEL:
        return _cancelled(said, text, now, heard), ""
    if do == MOVE:
        return _moved(said, text, now, heard)
    return _put(do, said, text, _clean(args.get("promise")), now, heard)


def _put(do: str, said: str, text: str, promise: str, now: datetime, heard: str) -> Tuple[Optional[Order], str]:
    """Поставить: срок ``said`` (модель его не передала - из слов человека ``heard``), дело ``text`` и обещание."""
    if do not in (REMIND, ACT, TIMER):
        return None, "later_unknown"
    text = text or (promise if do == ACT else "")  # что сделать, модель иногда пишет только в обещании
    met = _awaited(do, said, promise, now, heard)
    if met is not None and later_spoken.is_spoken(met.who):
        return _on_word(met, do, text, promise, heard)
    if met is not None and later_events.is_event(met.who):
        return (None, "later_one") if later_events.several(met.said) else (_at_event(met, do, text, promise, _not_before(said, now)), "")
    if met is not None:
        return _at_meeting(met, do, text, promise, _not_before(said, now), heard)
    return _at_time(do, said, text, promise, now, heard)


def _at_time(do: str, said: str, text: str, promise: str, now: datetime, heard: str) -> Tuple[Optional[Order], str]:
    """Поставить на срок ``said``. Чайника робот не заметит, что бы тогда ни просили сделать, - о нём и отказ, а не «что сделать?»."""
    when, term = _term(do, said, now, heard), said or heard
    refused = _refused(when, now, term)
    if do != TIMER and not text and refused in _HEARD_ALL:
        return None, "later_empty"
    return (None, refused) if refused or when is None else (_in_time(do, when, text, promise, now, term, heard), "")


def _awaited(do: str, said: str, promise: str, now: datetime, heard: str) -> Optional[Meeting]:
    """Чего ждать вместо срока. «Передай Маше, что ужин готов» - встречи с ней, хотя о ней и не сказано."""
    met = later_events.awaited(said or heard, heard, told=bool(said), promise=promise)
    if do == TIMER or met is not None and (met.who or met.me):
        return met
    when = None if met else _term(do, said, now, heard)
    named = later_pass.condition(heard) if when is None or when.at <= now else ""
    return later_meet.meeting(named) if named else met


def _in_time(do: str, when: Moment, text: str, promise: str, now: datetime, term: str, heard: str) -> Order:
    """Дело на срок ``when``, названный словами ``term``."""
    if do == TIMER and not when.after:  # «таймер» на час, а не на срок - будильник
        return Order(REMIND, when, _timer_name(text) or (WAKE_UP if has_word(f"{text} {heard}", ("будильник", *_WAKING)) else TIME_OUT))
    if do == TIMER:
        return Order(do, when, _timer_name(text))
    if do == ACT and _wakes_me(_untimed(text, when, now, term), heard):  # будильник повторит, если не проснулись; «в семь» модель пишет и в what
        return Order(REMIND, when, WAKE_UP)
    return Order(do, when, _untimed(text, when, now, term), _untimed(promise, when, now, term))


def _at_meeting(met: Meeting, do: str, text: str, promise: str, since: Optional[datetime], heard: str) -> Tuple[Optional[Order], str]:
    """Поставить до встречи: сказать - слова кода, сделать - модели. «Скажи, когда придёт Маша» - только сказать, что пришла."""
    if not met.who and not met.me or later_meet.unnamed(heard, met):
        return None, "later_who"
    if " и " in met.who:
        return None, "later_one"
    what, own = later_meet.without(text), later_meet.about_himself(heard)
    tells = later_meet.only_tells(what, met.who)
    if do == ACT and not tells and not own:
        promised = later_meet.without(promise)
        return Order(ACT, None, what, promised[:1].lower() + promised[1:], meet=met, since=since), ""
    words, mine = "" if tells else later_meet.words_to_say(what), met.me or later_meet.to_me(heard)
    own = "" if tells or mine else own or (words if later_meet.from_himself(words) else "")
    return Order(REMIND, None, words, later_meet.saying(heard, words), meet=met, since=since, mine=mine, own=own), ""


def _at_event(met: Meeting, do: str, text: str, promise: str, since: Optional[datetime]) -> Order:
    """Поставить до события: передать слова тут некому - «напомни взять ключи», «скажи» говорят тому, кто просил."""
    what = later_events.without(text)
    if do == ACT and not later_events.only_tells(what, met.said):
        promised = later_events.without(promise)
        return Order(ACT, None, what, promised[:1].lower() + promised[1:], meet=met, since=since)
    words = "" if later_events.only_tells(what, met.said) else later_meet.words_to_say(what)
    return Order(REMIND, None, words, later_meet.REMINDS, meet=met, since=since, mine=True)


def _on_word(met: Meeting, do: str, text: str, promise: str, heard: str) -> Tuple[Optional[Order], str]:
    """Поставить на условное слово: просьбу исполнит модель, а слова робот скажет сам: «на слово „пароль“ говори „отзыв“»."""
    what, promised = (later_spoken.without(one, met.who) or one for one in (text, promise))
    empty = not what or later_spoken.awaited(what, told=True) is not None
    refused = later_spoken.why_not(met.who) or ("later_empty" if empty else "")
    if refused:
        return None, refused
    if do == ACT:
        return Order(ACT, None, what, promised[:1].lower() + promised[1:], meet=met), ""
    verb = later_meet.REMINDS if has_word(heard, ("напомн", "напомин")) else later_meet.SAYS
    return Order(REMIND, None, later_meet.words_to_say(what), verb, meet=met, mine=True), ""


def _not_before(said: str, now: datetime) -> Optional[datetime]:
    """«Завтра, когда придёт Степаныч» - с начала завтрашнего дня, «вечером, когда…» - незадолго до вечера."""
    day = day_said(said)
    if not day:
        return None
    part = has_word(day, tuple(_PART_HOURS))
    when = _moment(day if part else f"{day} утром", now)
    if when is None:
        return None
    return when.at - timedelta(hours=4) if part else when.at.replace(hour=0, minute=0)


def _term(do: str, said: str, now: datetime, heard: str) -> Optional[Moment]:
    if do == TIMER:
        return _length(said, now) or _moment(said, now)
    return _moment(said, now) if said else _overheard(heard, now)


def _wakes_me(text: str, heard: str) -> bool:
    """«Разбуди меня» - будильник, а не дело робота; «разбуди Машу» - дело. О себе человек сказал «меня», а модель - его именем: «разбуди
    Сашу» (1 ответ из 2, сухой стенд 28.12.2026)."""
    words = tokens(text)
    himself = set(words[1:]) <= _ME or len(words) == 2 and bool(_HEARD_ME.search(heard.lower()))
    return bool(words) and words[0].startswith(_WAKE) and himself


def _timer_name(text: str) -> str:
    """Для чего таймер. «Три минуты» и «таймер» - не для чего: вышло бы «Таймер «три минуты» на три минуты поставил»."""
    phrase = Phrase(text)
    span = next(spans(phrase.line), None)
    rest = phrase.cut(span.start, span.end) if span else phrase
    named = [word.said for word in rest.words if word.said not in _SMALL and not _kind_of(word.said)]
    return text if named else ""


def _untimed(text: str, when: Moment, now: datetime, term: str) -> str:
    """Дело без его же срока ``term``. Модель повторяет срок и в обещании: «Каждые десять минут буду объезжать этаж каждые десять
    минут», «Завтра в десять утра завтра съезжу на кухню»."""
    said, rest = moment(Phrase(text), now, free=True)
    same = said and (said.every, said.after) == (when.every, when.after) and (when.every or when.after or _same_hour(said.at, when.at))
    return without_term(rest.spoken() if same and rest.words else text, term)


def _refused(when: Optional[Moment], now: datetime, said: str) -> str:
    """Почему срок не годится; ``said`` - его слова: «завтра» без часа - вопрос «Во сколько?», а не «не понял», «когда закипит чайник» -
    событие, которого робот не заметит."""
    if when is None and has_form(said, _EVENT):
        return later_events.why_not(said) or "later_event"
    if when is None:
        return "later_no_hour" if names_day(said) else "later_no_time"
    if when.at <= now:
        return "later_past"
    return "later_often" if 0 < when.every < EVERY_MIN_S else ""


def _cancelled(said: str, text: str, now: datetime, heard: str) -> Order:
    """Что отменить. На «отмени таймер» модель шлёт и «все» - вместе с таймером снялись бы и напоминания: «всё» и вид дела - по
    словам человека."""
    every = not _ALL.isdisjoint(tokens(heard or text))
    named, rest = moment(Phrase(text), now, free=True)  # «разбудить завтра в семь» - и что, и на когда
    text = without_term(rest.spoken(), text) if named else text
    met = later_events.awaited(said, told=True)
    when = None if met else _moment(said, now) if said else named
    text = f"{text} {_whom(met)}" if met else text  # «когда Маша придёт, ничего не говори» - дело до встречи с Машей
    return Order(CANCEL, when, _with_kinds(text, heard), every=every, enough=has_word(heard, _ENOUGH))


def _whom(met: Meeting) -> str:
    """Чем условие отличает дело от других: имя, условное слово - или слова события."""
    if later_spoken.is_spoken(met.who):
        return later_spoken.shown(met.said)
    return met.said.partition(" ")[2] if later_events.is_event(met.who) else met.who


def _with_kinds(text: str, heard: str) -> str:
    return " ".join([text, *(word for word in tokens(heard) if _kind_of(word))]).strip()


def _moved(said: str, text: str, now: datetime, heard: str) -> Tuple[Optional[Order], str]:
    """Новый срок: «давай лучше в восемь», «раз в час», «добавь ещё пять минут» - или встреча: «лучше когда придёт Петя»."""
    met = later_events.awaited(said, told=True)
    refused = later_spoken.why_not(met.who) if met and later_spoken.is_spoken(met.who) else ""
    if met and (met.who or met.me):
        return (None, refused) if refused else (Order(MOVE, None, _with_kinds(text, heard), meet=met, since=_not_before(said, now)), "")
    shift = _shift(said, heard)
    when = None if shift else _moment(said, now)
    refused = "" if shift else _refused(when, now, said)
    alone = when is not None and not (when.days or when.every or when.after or names_day(said))
    return (None, refused) if refused else (Order(MOVE, when, _with_kinds(text, heard), shift=shift, hour=said if alone else ""), "")


def hour_on(said: str, at: datetime) -> Optional[datetime]:
    """Назвали только час, а дело - на ``at``: тот же день. «Завтра в девять» - «лучше в десять» - завтра в десять утра, «сегодня в семь
    вечера» - «лучше в восемь» - в восемь вечера: утра или вечера - ближе к прежнему сроку."""
    day = at.replace(hour=0, minute=0, second=0, microsecond=0)
    found = [_moment(said, start) for start in (day - timedelta(minutes=1), day.replace(hour=12) - timedelta(minutes=1))]
    near = [when.at for when in found if when and when.at.date() == day.date()]
    return min(near, key=lambda one: abs(one - at), default=None)


def _shift(said: str, heard: str) -> int:
    """На сколько сдвинуть; срок назван заново - 0. На «добавь ещё пять минут» модель шлёт и «ещё 5 минут», и готовые «25 минут»:
    сдвиг - то, что назвал сам человек, и без «через»: «давай попозже, через час» - это через час."""
    words = f"{said} {heard}"
    sign = -1 if has_word(words, _SOONER) else 1 if has_word(words, _LONGER) else 0
    span = next(spans(Phrase(said).line), None)
    named: Dict[int, str] = {}
    for one in spans(Phrase(heard).line):  # с предлогом срок идёт раньше, чем он же без предлога
        named.setdefault(one.seconds, one.link)
    if not sign or not span or named and named.get(span.seconds, "через") == "через":
        return 0
    return sign * span.seconds


def meant(deeds: Sequence[Tuple[Deed, datetime]], order: Order) -> List[Deed]:
    """О каких делах речь; ``datetime`` - срок дела. О манере - с тем же человеком та же манера, иначе - вид, час и слова."""
    if order.manner and order.meet:
        return _with_manner([deed for deed, _ in deeds], order.manner, order.meet.who)
    return _by_words(deeds, order)


def _by_words(deeds: Sequence[Tuple[Deed, datetime]], order: Order) -> List[Deed]:
    """Вид, час и слова. Модель пересказывает просьбу («объезд столовой и холла», а просили «объезжай столовую и холл») - то дело, где
    её слов больше; ни одного - такого дела нет."""
    kinds, words = _told_apart(order.text)
    hour = order.when.at if order.when and order.do == CANCEL else None
    fit = [deed for deed, at in deeds if _is_kind(deed, kinds) and (not hour or not deed.meet and _same_hour(at, hour))]
    most = max((_said(deed, words) for deed in fit), default=0)
    if most or not words:
        return [deed for deed in fit if _said(deed, words) == most]
    return _the_repeat(fit) if order.enough else []


def _with_manner(deeds: Sequence[Deed], mode: str, who: str) -> List[Deed]:
    """«Хватит говорить с Денчиком на китайском» - манера с ним (``later_manner``)."""
    return [deed for deed in deeds if deed.manner == mode and later_meet.is_him(deed.meet, (who,))]


def _the_repeat(deeds: Sequence[Deed]) -> List[Deed]:
    """«Хватит говорить время», а дело - «говори, который час»: повтор один - речь о нём."""
    again = [deed for deed in deeds if deed.every or deed.days or deed.each]
    return again if len(again) == 1 else []


def _is_kind(deed: Deed, kinds: FrozenSet[str]) -> bool:
    """«Отмени будильник» - будильник и дело «разбуди Машу»; «отмени напоминание» - и будильник."""
    wakes = deed.text == WAKE_UP or has_word(deed.text, _WAKING)
    return deed.kind in kinds or wakes and bool(kinds & {REMIND, WAKE_KIND})


def _told_apart(text: str) -> Tuple[FrozenSet[str], List[str]]:
    """Какого вида дело назвали (не назвали - любого) и остальные его слова: «таймер для пиццы» - таймер и «пицца»."""
    words = [word for word in tokens(text) if word not in _SMALL and word not in _ALL]
    kinds = frozenset(filter(None, map(_kind_of, words)))
    return kinds or frozenset((REMIND, ACT, TIMER)), [word for word in words if not _kind_of(word)]


def _said(deed: Deed, words: Sequence[str]) -> int:
    """Сколько из слов есть в деле."""
    told = tokens(f"{deed.text} {deed.promise} {deed.said}")
    return sum(any(same_word(word, other) for other in told) for word in words)


def _same_hour(one: datetime, other: datetime) -> bool:
    """«Отмени будильник на семь» - и утра, и вечера."""
    return (one.hour % 12, one.minute) == (other.hour % 12, other.minute)


def _kind_of(word: str) -> str:
    """Вид дела, который назвали этим словом: «таймеры» - таймер, «разбудить» - будильник; другое слово - пусто."""
    return next((kind for name, kind in _KIND_NAMES.items() if same_word(word, name)), WAKE_KIND if word.startswith(_WAKING) else "")


#: Аргумент в кавычках целиком: «"про врача"». Кавычки внутри - слова человека: «скажи „отзыв“».
_IN_QUOTES = re.compile(r"[«\"„“](?P<words>[^«»\"„“”]*)[»\"“”]")


def _clean(value: Any) -> str:
    text = " ".join(str(value or "").split()).strip(" .")
    quoted = _IN_QUOTES.fullmatch(text)
    return quoted["words"].strip(" .") if quoted else text


def _length(said: str, now: datetime) -> Optional[Moment]:
    """На сколько таймер: «5 минут», «полтора часа», «5» - минуты."""
    span = next(spans(Phrase(f"{said} минут" if said.isdigit() else said).line), None)
    return Moment(now + timedelta(seconds=span.seconds), after=span.seconds) if span else None


def _moment(said: str, now: datetime) -> Optional[Moment]:
    """Срок целиком. Час не назвали - «завтра утром» - берём обычный: на когда поставлено, робот говорит, и час можно поправить."""
    before = _BEFORE.fullmatch(said)
    if before:
        return _ahead_of(before["span"], _moment(before["at"], now), now)
    exact = _named(by_name(said, hour=False), now)
    if exact and not exact.after and not exact.every:  # «в обед, в час дня»: час назван, а имя - лишнее; «через час после обеда» - нет
        return exact
    said = by_name(said)
    usual = next((hour for part, hour in _PART_HOURS.items() if has_word(said, (part,))), 0)
    return _named(said, now) or (_named(f"{said} в {usual}", now) if usual else None)


def _overheard(heard: str, now: datetime) -> Optional[Moment]:
    """Срок из слов самого человека: модель его не передала («напомни перед сном выключить свет»)."""
    return moment(Phrase(by_name(heard)), now, free=True)[0] if heard else None


def _ahead_of(span: str, when: Optional[Moment], now: datetime) -> Optional[Moment]:
    """За столько до названного часа; повторы и «через» так не говорят."""
    early = _length(span, now)
    if early is None or when is None or when.days or when.every or when.after:
        return None
    return Moment(when.at - timedelta(seconds=early.after))


def _named(said: str, now: datetime) -> Optional[Moment]:
    exact = re.fullmatch(r"(\d{4}-\d\d-\d\d)[T ](\d?\d):(\d\d)(?::\d\d)?", said)
    if exact:
        return Moment(datetime.fromisoformat(exact[1]) + timedelta(hours=int(exact[2]), minutes=int(exact[3])))
    for form in (said, f"в {said}", f"через {said}"):  # «7» и «20 минут» - тоже ответ на «когда»
        when, rest = moment(Phrase(form), now)
        if when and all(word.said in _AROUND for word in rest.words):
            return _by_day(when)
    return None


def _by_day(when: Moment) -> Moment:
    """«Через неделю» сказали ночью, а час не назвали: будить в тот же час ночи не просили - утром."""
    asleep = not _DAY_HOURS[0] <= when.at.hour < _DAY_HOURS[1]
    if when.every or not when.after or when.after % DAY or not asleep:
        return when
    return when._replace(at=when.at.replace(hour=_MORNING, minute=0), after=0)


__all__ = ["CANCEL", "EVERY_MIN_S", "LIST", "MOVE", "Order", "hour_on", "meant", "order_of"]
