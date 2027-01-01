"""Дело до встречи с человеком (``later``, ADR-0182): «когда придёт Маша, передай ей…», «когда встретишь Степаныча, спроси…».

Условие код берёт из слов: событие («придёт», «встретишь», «вернусь») и кого ждать. Других событий («когда закипит чайник», «когда
Маша уйдёт») робот не замечает - условия тогда нет. Кого он увидел и узнал по голосу, говорит диалог
(``rob_box_dialog_host.meet_watch``), дело - у владельца списка (:meth:`later.Later.met`).
"""

from __future__ import annotations

import re
from typing import List, Mapping, NamedTuple, Optional, Sequence

from rob_box_dialog.person_names import same_person
from rob_box_dialog.words import has_word

#: ``Meeting.who``: кто угодно.
ANYONE = "*"
#: Что робот делает при встрече со словами: напоминает или передаёт; на условное слово - говорит.
REMINDS, TELLS, SAYS = "напомню", "передам", "скажу"

_TOKEN = re.compile(r"[\w-]+|[,.;:!?—–]")
#: С чего начинается условие; «при встрече со Степанычем» - сразу и событие. «Как» - ещё и вопрос («расскажи, как люди приходят к успеху»):
#: условие с ним - только о том, что будет.
_LEADS = frozenset("когда как если едва".split())
_WILL = ("придет", "придут", "приед", "верн", "появит", "появят", "войдет", "зайдет", "подойдет", "встретиш", "встретит", "увидиш",
         "увидит", "заметиш", "заметит")
_AT_SIGHT = frozenset("встрече виде появлении".split())
#: Пришёл сам: «придёт», «вернулась», «заходит».
_COMES = ("прид", "приш", "приход", "прие", "верне", "верну", "возвра", "появ", "войд", "вош", "вход", "зайд", "заш", "заход", "подойд",
          "подош", "подход", "покаж", "объяв", "загля", "явит", "явят", "нагря", "пожалу", "прибу", "прибеж", "прибега", "забеж", "забега", "прилет",
          "встретитс", "попад")
#: Увидел робот - и как он говорит об этом сам.
_SEES = {"встретишь": "встречу", "встретите": "встречу", "увидишь": "увижу", "увидите": "увижу", "видишь": "вижу", "заметишь": "замечу",
         "заметите": "замечу", "повстречаешь": "повстречаю", "встретишься": "встречусь", "увидишься": "увижусь"}
#: «Вернусь» - «вернёшься»: событие, о котором человек говорит сам.
_I_COME = {"вернусь": "вернёшься", "приду": "придёшь", "приеду": "приедешь", "зайду": "зайдёшь", "подойду": "подойдёшь", "войду": "войдёшь",
           "появлюсь": "появишься", "возвращусь": "возвратишься", "загляну": "заглянешь", "покажусь": "покажешься"}
#: Чужие слова - своими: «ко мне придёт мой брат» - «к тебе придёт твой брат».
_TURNED = {**_SEES, **_I_COME, "мне": "тебе", "меня": "тебя", "мной": "тобой", "ко": "к", "нам": "вам", "нас": "вас", "мой": "твой", "моя": "твоя",
           "мою": "твою", "моего": "твоего", "мои": "твои", "моих": "твоих", "наш": "ваш", "наша": "ваша", "нашу": "вашу", "нашего": "вашего",
           "тебе": "мне", "тебя": "меня", "тобой": "мной"}
_ANY = frozenset("кто кого кто-нибудь кого-нибудь кто-то кого-то кто-либо кого-либо люди людей народ человек человека гость гостя гости гостей "
                 "посетитель посетителя посетители посетителей клиент клиента клиенты клиентов".split())
#: «Если меня будут искать» - придёт кто-нибудь; так же и «когда ко мне придут».
_SEEKS, _ANYBODY_COMES = ("искать", "ищ", "спрашива", "спрос"), "когда кто-нибудь придёт"
#: Чего робот не заметит, а просят часто: «когда Маша уснёт, выключи музыку» - пусть скажет сам.
_SLEEPS = re.compile(r"(?<!\w)(?:когда|как только|если)(?: [\w-]+){0,4} (?:усн|засн|просн)", re.IGNORECASE)
#: Такого не узнать: чужой он или свой, все ли пришли.
_UNSEEN, _ALL = ("незнаком", "чуж", "посторон", "неизвест"), frozenset("все всех всем никто никого".split())
_SHE = frozenset("он она они его ее их него нее них".split())
#: Приходят и не люди: робот их не узнает.
_THINGS = ("посылк", "почт", "письм", "заказ", "доставк", "пицц", "врем", "час", "лет", "зим", "весн", "осен", "автобус", "такси", "поезд", "лифт",
           "сообщени", "смс", "звонок", "зарплат", "ответ", "очеред", "утро", "вечер", "ночь", "деньг", "мысл", "кот", "кош", "соба", "пес",
           "возможн", "шанс", "настроен", "желан", "иде", "интернет", "сет", "связ", "сигнал", "свет", "вод", "новост", "результат", "солнц",
           "дожд", "снег", "ошибк", "проблем", "ключ", "кошел", "очк", "пульт")
_PREPOSITIONS = frozenset("в во на из изо с со к ко от у по до после через за перед для при".split())
_FILLERS = frozenset("я ты вы сюда туда домой здесь тут там снова опять уже наконец вдруг только лишь раз нибудь то либо сам сама сами этот эта "
                     "эти этого эту что потом сегодня завтра послезавтра утром днем вечером ночью мой моя мои мою моего наш наша нашу наши нашего "
                     "мне меня нам нас тебе тебя следующий".split())
_EACH = ("кажд", "всяк", "всегда")
#: Чем просят сказать - и кому: себе или встреченному.
_SAY = ("скаж", "сказа", "сообщ", "переда", "напомн", "напомин", "говор", "предупре", "позов", "позва", "напиш", "написа", "крикн", "маякн", "объяв",
        "знать", "дай")
_TO_ME = re.compile(r"(?<!\w)(?:скажи|сообщи|передай|напомни|предупреди|напиши|пришли|позови|крикни|маякни|говори|напоминай)\w* (?:мне|нам|меня|нас)"
                    r"(?!\w)|(?<!\w)(?:мне|нам|меня|нас) (?:скажи|сообщи|передай|напомни|предупреди|напиши|позови)|(?<!\w)дай\w* (?:мне |нам )?знать")
#: «Передай Маше, что ужин в холодильнике» - «ужин в холодильнике».
_SAID_WHAT = re.compile(r"(?:скажи|сказать|скажет|сообщи|сообщить|передай|передать|напомни|напомнить)\w*(?: [\w-]+){0,3}?,? что |"
                        r"(?:скажи|сказать|сообщи|сообщить|передай|передать|напомни|напомнить)\w*(?: (?:ему|ей|им|мне|нам|всем))?:? |что ",
                        re.IGNORECASE)
_QUOTED = re.compile(r"(?<!\w)(?:(?:скажи|сообщи|передай|напомни)\w*(?: [\w-]+){0,3}?,? (?:что )?(?=(?:что |чтобы?|пусть))|(?=пусть ))"
                     r"(?:что )?(?P<words>.+)", re.IGNORECASE)
_NOTICE = frozenset("что об этом о том приход приходе приходу здесь тут дверь двери дверью за в он она рядом пришедший мне нам сюда уже "
                    "наконец тебя тебе вас вам хозяина хозяину хозяин собеседнику".split())
_TOPIC = re.compile(r"(?:про|о|об|обо|насч[её]т)\s", re.IGNORECASE)
_GREETING, _SO_THAT = re.compile(r"(?:[а-яё]+(?:ой|ый|ий|ое|ее) )?(?:привет|спасибо)\w*$", re.IGNORECASE), re.compile(r"чтобы?\s", re.IGNORECASE)
_RETELLS = re.compile(r"(?<!\w)(?:тому|кто|чтобы?|перед\w+|сказ\w+|прос\w+|от|ты|теб\w+)(?!\w)")
_MYSELF = frozenset("я мне меня мной мой моя мое мои мою моей мы нам нас нами наш наша наше наши нашу".split())


class Meeting(NamedTuple):
    """Кого ждать: ``who`` - имя, как его сказали, или :data:`ANYONE`; пусто - не назвали («когда она придёт»). ``me`` - самого
    просящего, ``back`` - уходил и вернулся, ``again`` - каждый раз, ``said`` - условие словами робота: «когда встречу Степаныча»."""

    who: str = ""
    said: str = ""
    me: bool = False
    back: bool = False
    again: bool = False


class _Clause(NamedTuple):
    """Условие в словах: где стоит и слово-событие."""

    start: int
    event: int
    end: int


def meeting(said: str, heard: str = "", told: bool = False) -> Optional[Meeting]:
    """Кого ждать по словам условия ``said``; нет в них такого - ``None``. ``heard`` - слова человека: «каждый раз» модель теряет.
    ``told`` - условие пересказала модель: «когда увижу Машу» - это «увидишь»."""
    words = _TOKEN.findall(said or "")
    words = asked(words) if told else words
    clause = _clause(words)
    if clause is None:
        return None
    inside = [word for word in words[clause.start:clause.end] if word[:1].isalnum()]
    event, plain = _plain(words[clause.event]), [_plain(word) for word in inside]
    me = event in _I_COME or "я" in plain or event in _SEES and "меня" in plain
    who = "" if me else _who(words[clause.event:clause.end] + words[clause.start:clause.event], plain)
    if who is None:
        return None
    if who == ANYONE and event.startswith(_SEEKS):  # что его ищут, робот не узнает: скажет тому, кто придёт
        inside = _ANYBODY_COMES.split()
    again = each_time(f"{said} {heard}")
    return Meeting(who, turned(inside, again), me, me or _comes_back(event, plain), again)


def _comes_back(event: str, words: Sequence[str]) -> bool:
    return event.startswith(("верн", "возвра")) or not {"снова", "опять"}.isdisjoint(words)


def unnamed(heard: str, met: Meeting) -> bool:
    """«Передай ей, когда она придёт» - кому, не сказали, а модель прислала «когда кто-нибудь придёт» (4 из 6)."""
    asked = meeting(heard) if met.who == ANYONE else None
    return asked is not None and not asked.who and not asked.me


def sleeps(text: str) -> bool:
    """«Когда Маша уснёт, выключи музыку»: робот этого не увидит, но без тула обещал бы словами."""
    return bool(_SLEEPS.search(text or ""))


def waits(text: str) -> bool:
    """Просят ли в реплике что-то сделать при встрече; «когда придёт Маша?» - вопрос."""
    words = _TOKEN.findall(text or "")
    clause = _clause(words)
    if clause is None or meeting(" ".join(words[clause.start:clause.end])) is None:
        return False
    return asks_more(words[:clause.start] + words[clause.end:]) or _asks(words[clause.event + 1:clause.end])


def asks_more(rest: Sequence[str]) -> bool:
    """Есть ли, кроме условия, сама просьба: «когда придёт Маша?» - вопрос."""
    return any(word[:1].isalnum() and (len(word) > 3 or _asks([word])) and not _wakes(word) for word in rest)


def each_time(text: str) -> bool:
    """«Каждый раз, когда…»."""
    return has_word(text, _EACH)


def without(text: str) -> str:
    """Дело без условия: «поздороваюсь с Машей, когда она придёт» - «поздороваюсь с Машей», «скажу, как только увижу Дениса» - «скажу»."""
    words = list(_TOKEN.finditer(text or ""))
    clause = _clause(asked([word[0] for word in words]))
    if clause is None:
        return text
    return cut(text, words[clause.start].start(), words[clause.end - 1].end())


def cut(text: str, start: int, end: int) -> str:
    """Дело без слов условия. «Каждый раз» - тоже условие: робот говорит его первым."""
    kept = " ".join(f"{text[:start].rstrip(' ,—–-')} {text[end:].lstrip(' ,—–-')}".split())
    return re.sub(r"(?<!\w)кажд\w+ раз,?(?:\s+|$)", "", kept, flags=re.IGNORECASE).strip()


def asked(words: Sequence[str]) -> List[str]:
    """Слова робота - словами просьбы: «увижу» - «увидишь»."""
    theirs = {own: said for said, own in _SEES.items()}
    return [theirs.get(_plain(word), word) for word in words]


def words_to_say(text: str) -> str:
    """Что передать или напомнить: «передать Маше, что ужин в холодильнике» - «ужин в холодильнике»."""
    found = _SAID_WHAT.match(text)
    rest = text[found.end():] if found else text
    return rest if rest.strip() else text


def only_tells(text: str, who: str) -> bool:
    """Просят лишь сообщить о приходе: «кто-то пришёл», «сказать, что Денис здесь»."""
    return all(about_coming(word, who) for word in map(_plain, re.findall(r"[\w-]+", text)))


def to_me(heard: str) -> bool:
    """Сказать велят самому просящему: «напомни мне отдать ей книгу», «дай знать»."""
    return bool(_TO_ME.search(_flat(heard)))


def saying(heard: str, words: str) -> str:
    """Что робот делает со словами: «напомни ей позвонить» и «про отчёт» - напомнит, остальное передаст."""
    return REMINDS if has_word(heard, ("напомн", "напомин")) or _TOPIC.match(words) else TELLS


def told(words: str) -> str:
    """Слова после «передам» и «напомню»: « про отчёт», « привет», «, чтобы зашла», «: ужин в холодильнике»."""
    if _TOPIC.match(words) or _GREETING.match(words):
        return f" {words}"
    return f", {words}" if _SO_THAT.match(words) else f": {words}"


def asks(words: str) -> bool:
    """Просят спросить: ответ нужен тому, кто просил."""
    return has_word(words, ("спрос", "спраш", "узна", "уточн", "поинтерес", "выясн"))


def about_himself(heard: str) -> str:
    """Что человек просит передать о себе, его словами: «передай ей, что я задержусь» - «я задержусь». Модель их пересказывает: «ты
    задержишься», «хозяин задержится» (4 из 6, сухой стенд 28.12.2026)."""
    quoted = _QUOTED.search(without(heard))
    return quoted["words"].strip(" .!?") if quoted and from_himself(quoted["words"]) else ""


def from_himself(words: str) -> bool:
    """Слова просящего о себе: «я задержусь» - без его имени их не понять."""
    return not _MYSELF.isdisjoint(_flat(words).split())


def names_him(words: str, who: str) -> bool:
    """Назван ли в словах тот, кто просил: «Саша задержится»."""
    return any(same_person(word, who) for word in _flat(words).split())


def retold(words: str) -> bool:
    """Модель пересказала саму просьбу, а не слова: «тому, кто ищет Сашу: Саша в столовой», «ты задержишься, от Саши»."""
    return bool(_RETELLS.search(_plain(words)))


def is_him(who: str, names: Sequence[str]) -> bool:
    """Тот ли это человек: ``names`` - имя и клички встреченного."""
    return any(same_person(who, name) for name in names)


def about_coming(word: str, who: str = ANYONE) -> bool:
    """Слово лишь о том, что кто-то пришёл: «сообщи», «здесь», «вижу», само имя."""
    return (word in _NOTICE or word in _ANY or word in _SHE or word.startswith((*_COMES, *_SAY, "вижу", "увид"))
            or who != ANYONE and same_person(word, who))


def lifeless(word: str) -> bool:
    """Приходит и уходит не человек: «дождь», «поезд», «почта». С большой буквы - имя."""
    return word[:1].islower() and _plain(word).startswith(_THINGS)


def is_seen(word: str) -> bool:
    """«Увидишь», «встретишь»: замечает робот."""
    return _plain(word) in _SEES


def is_coming(word: str) -> bool:
    """«Придёт», «забежит»: приходит сам."""
    return _plain(word).startswith(_COMES)


def _clause(words: Sequence[str]) -> Optional[_Clause]:
    """Где в словах условие с событием, которое робот заметит."""
    for start, word in enumerate(words):
        lead = _plain(word)
        if lead == "при" and start + 1 < len(words) and _plain(words[start + 1]) in _AT_SIGHT:
            return _Clause(start, start + 1, clause_end(words, start + 2))
        if lead not in _LEADS:
            continue
        end = clause_end(words, start + 1)
        event = next((at for at in range(start + 1, end) if _is_event(words, at) and (lead != "как" or _will_be(words, start, at))), None)
        if event is not None:
            return _Clause(start, event, end)
    return None


def clause_end(words: Sequence[str], start: int) -> int:
    """Где условие кончается: запятая, точка или сама просьба («когда придёт Маша передай ей…» - запятые распознавание теряет)."""
    return next((at for at in range(start, len(words)) if not words[at][:1].isalnum() or at > start and asks_at(words, at)), len(words))


def asks_at(words: Sequence[str], at: int) -> bool:
    """Начинается ли здесь просьба: «передай», «включи». «Когда увидишь кошку пришли фото» - просьба, «когда гости пришли домой» - нет."""
    sends = _plain(words[at]) == "пришли" and any(_plain(word).startswith(_SENT) for word in words[at + 1:at + 3])
    return sends or _asks(words[at:at + 1])


def _will_be(words: Sequence[str], start: int, at: int) -> bool:
    """«Как только придёт», «как увидишь» - условие; «расскажи, как пришла Маша» - нет."""
    return _plain(words[start + 1]) == "только" or _plain(words[at]).startswith(_WILL)


def _is_event(words: Sequence[str], at: int) -> bool:
    word, before = _plain(words[at]), _plain(words[at - 1])
    if word in _SEES or word in _I_COME:
        return before != "не"
    if word.startswith(_SEEKS):
        return before == "будут" and word == "искать" or any(_plain(one) in ("меня", "мной", "нас") for one in words)
    # «когда приедешь в столовую» - о самом роботе, «когда мы придём» - о нём и о просящем
    ours = word.endswith(("ешь", "ишь", "ешься", "ишься", "ете", "ите", "ем", "им", "емся", "имся", "ть"))
    return word.startswith(_COMES) and before != "не" and not ours


#: Повелительное: с него начинается сама просьба.
_IMPERATIVE = re.compile(r"\w{2,}(?:[аяеуюи]й|[аяеуюи]йте|[жшчщдтсзнмлрвпб]и|[жшчщдтсзнмлрвпб]ите|[йи]ся|ись|тесь)|"
                         r"(?:по|вы|от|до|при|о)?ставь|поздравь|отправь|(?:до|у|при)бавь|приготовь|проверь|встань|познакомь(?:ся)?|останься|"
                         r"(?:с|за|под|про)?пой|(?:от|за|при|на)крой|(?:по)?стой|(?:по|на)строй|успокой|дай|иди|жди|спи|ляг|будь|бей|"
                         r"(?:подъ|объ|отъ|за|вы|при|у)?едь|(?:встре|отве|отме)ть|(?:вз|за)?глянь|с?кинь|брось|(?:за|раз)?жги|помоги|(?:по|под|у|при)?беги")
#: Что шлют - и кому: «пришли фото», «пришли мне её снимок».
_SENT = ("мне", "нам", "сюда", "фот", "сним", "картин", "кадр", "видео", "сообщени", "список", "ссылк", "чат", "телеграм")
_NOT_ASKING = frozenset("или если они люди гости дети свои мои твои наши ваши эти андрей алексей сергей николай матвей тимофей евсей кстати "
                        "почти внутри позади посетители родители клиенты друзья ели пришли зашли вошли вернулись подошли песни двери ключи вещи ночи "
                        "связи ладоши такси соседи врачи строители малыши парни товарищи новости".split())


def _asks(words: Sequence[str]) -> bool:
    """Есть ли среди слов просьба: «передай», «спроси», «включи»."""
    return any(word[:1].islower() and _IMPERATIVE.fullmatch(_plain(word)) and _plain(word) not in _NOT_ASKING and _plain(word) not in _SEES
               for word in words)


def _who(words: Sequence[str], plain: Sequence[str]) -> Optional[str]:
    """Кого ждать: имя - слова с большой буквы или то, что останется без служебных. ``None`` - не человека или не узнать кого."""
    if not _ALL.isdisjoint(plain) or any(word.startswith(_UNSEEN) for word in plain):
        return None
    named = _named([words[0], *(word for word in words[1:] if _plain(word) not in _LEADS and not _plain(word).startswith("буд"))])
    if named:
        return None if named[0].islower() and _plain(named).startswith(_THINGS) else named
    # «если меня будут искать», «когда ко мне придут» - кто угодно
    crowd = _plain(words[0]).startswith(_SEEKS) or _plain(words[0]).endswith(("ут", "ют", "ат", "ят")) and _SHE.isdisjoint(plain)
    return ANYONE if crowd or not _ANY.isdisjoint(plain) else ""


def _named(words: Sequence[str]) -> str:
    """Имя после слова-события (оно первое): «придёт Пётр Сергеевич из бухгалтерии» - «Пётр Сергеевич»."""
    kept: List[str] = []
    skip = False
    for number, word in enumerate(words[1:], 1):
        plain, before = _plain(word), _plain(words[number - 1])
        if plain in _PREPOSITIONS:
            skip = not (plain in ("с", "со") and (before in _AT_SIGHT or before.endswith("ься")))
            continue
        if not skip and _nameable(plain):
            kept.append(word)
        skip = False
    if "и" in kept[1:-1]:  # «Маша и Петя» - двое
        return " ".join(kept)
    big = [word for word in kept if word[0].isupper()]
    return " ".join((big or kept)[:3])


def _nameable(word: str) -> bool:
    return word[:1].isalpha() and word not in _FILLERS and word not in _ANY and word not in _SHE and not word.startswith(_EACH)


def turned(words: Sequence[str], again: bool, more: Mapping[str, str] = {}) -> str:
    """Условие словами робота: «когда ты встретишь Степаныча» - «когда встречу Степаныча»; ``more`` - чьи ещё слова он переворачивает."""
    own = {**_TURNED, **more}
    said = [own.get(_plain(word), word) for word in words if _plain(word) not in ("ты", "вы", "я")]
    text = " ".join([said[0].lower(), *said[1:]]) if said else ""
    return f"каждый раз, {text}" if again else text


def _wakes(word: str) -> bool:
    return _plain(word).startswith(("робот", "робби", "роббокс", "слушай", "послушай", "знаешь", "интересно"))


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")


def _flat(text: str) -> str:
    return " ".join(re.findall(r"[\w-]+", _plain(text or "")))


__all__ = ["ANYONE", "Meeting", "REMINDS", "SAYS", "TELLS", "about_coming", "about_himself", "asked", "asks", "asks_at", "asks_more", "clause_end", "cut", "each_time",
           "from_himself", "is_coming", "is_him", "is_seen", "lifeless", "meeting", "names_him", "only_tells", "retold", "saying", "sleeps", "to_me", "told",
           "turned", "unnamed", "waits", "without", "words_to_say"]
