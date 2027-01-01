"""Детские словечки и мемы: «я тебя могну», «сикс севен», «минус аура».

Дети сказали колонке «я тебя могну» - она ответила «не знаю такого слова» (Шифу, 01.01.2027: «не шарит в трендах»). Модель учили
раньше, чем эти слова появились, а системный промпт и так под потолком. Поэтому слова лежат файлом ``data/slang.txt`` - его правят
без кода, а код (ADR-0148) узнаёт их в реплике и дописывает к ней пометку: что это и как на это отвечают. В обычном ходе пометки
нет. Чистый модуль.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, FrozenSet, List, Optional, Sequence, Tuple

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens, strip_wake_word

SAYINGS_FILE = Path(__file__).with_name("data") / "slang.txt"

#: Сказали словечко: отвечают в тон, а не словарной статьёй.
NOTE = (" [детские словечки: {sayings}. Отвечай в тон, одной короткой фразой, и сам слово не объясняй. Просят о деле - сделай его, а "
        "словечко подхвати мимоходом; если речь о другом, пометку забудь]")
#: Спросили, что оно значит.
MEANING_NOTE = " [детские словечки: {sayings}. Спрашивают, что это: объясни просто, одной-двумя фразами, с примером]"
#: Спросили о самих трендах: «какие сейчас мемы?».
TRENDS_NOTE = " [сейчас в ходу: {sayings}. Назови два-три, как свой человек; других не выдумывай]"
#: Больше словечек в пометке - уже словарь.
MOST_SAID = 2
MOST_TRENDS = 4
#: Столько последних записей окна (реплика и ответ - две) ещё помнят словечко: «я тебя могну» → «а что это значит?».
RECENT = 4

#: Связки, которые не мешают словечку быть всей репликой: «ну это база».
_FILLER: FrozenSet[str] = frozenset("а и ну да о ой эй вот же просто бро слушай короче".split())
_MEANING = re.compile(r"\b(?:значит|означает|что (?:это )?такое|что за слово|объясни\w*|поясни\w*)\b|^(?:а )?(?:это что|что это)$")
_TRENDS = re.compile(r"\b(?:мем(?:ы|ов|ах|ами|чик\w*|ас\w*)?|тренд\w*|сленг\w*|(?:модн|молодежн|детск|нов)\w+ слов\w+|словечк\w+)\b")


@dataclass(frozen=True)
class Saying:
    """Строка файла: что говорят, что это и как на это отвечают."""

    name: str
    what: str
    manner: str
    anywhere: Optional["re.Pattern[str]"]
    #: Формы, у которых есть и обычный смысл («шесть семь»): узнаются, только если кроме них ничего не сказано.
    alone: Optional["re.Pattern[str]"]

    def find(self, said: str) -> Optional[Tuple[int, str]]:
        """Где в реплике (:func:`_plain`) словечко и как оно прозвучало."""
        found = self.anywhere.search(said) if self.anywhere else None
        if found is not None:
            return found.start(), found.group()
        bare = " ".join(word for word in said.split() if word not in _FILLER)
        return (0, bare) if self.alone and self.alone.fullmatch(bare) else None


def _plain(text: str, wake_words: Optional[Sequence[str]] = None) -> str:
    """Слова реплики без обращения и знаков; «сикс-севен» - это «сикс севен»."""
    return " ".join(name_tokens(strip_wake_word(text, wake_words).replace("-", " ")))


def _any_of(forms: Sequence[str]) -> str:
    return "|".join(re.escape(form).replace(r"\*", r"\w*") for form in forms)


def _saying(line: str) -> Saying:
    """Строка файла: «что говорят | что это | как ответить»."""
    said, what, manner = (field.strip() for field in line.split("|"))
    forms = [form.strip().lower().replace("ё", "е") for form in said.split(",")]
    if not (what and manner and all(form.strip("=* ") for form in forms)):
        raise ValueError("пустое место")
    anywhere = [form for form in forms if not form.startswith("=")]
    alone = [form[1:] for form in forms if form.startswith("=")]
    return Saying(
        (anywhere + alone)[0].replace("*", ""), what, manner,
        re.compile(rf"\b(?:{_any_of(anywhere)})\b") if anywhere else None,
        re.compile(rf"(?:{_any_of(alone)})(?: (?:{_any_of(alone)}))*") if alone else None)


def parsed(lines: str) -> Tuple[Saying, ...]:
    """Словечки из текста файла. Кривая строка - ошибка с её номером: молча пропущенное слово никто не заметит."""
    rows: List[Saying] = []
    for number, line in enumerate(lines.splitlines(), 1):
        if line.strip() and not line.startswith("#"):
            try:
                rows.append(_saying(line))
            except ValueError as error:
                raise ValueError(f"{SAYINGS_FILE.name}:{number}: нужно «что говорят | что это | как ответить»") from error
    return tuple(rows)


@functools.lru_cache(maxsize=1)
def sayings() -> Tuple[Saying, ...]:
    """Словечки из файла; читается один раз."""
    return parsed(SAYINGS_FILE.read_text(encoding="utf-8"))


def heard(text: str, wake_words: Optional[Sequence[str]] = None) -> List[Tuple[str, Saying]]:
    """Словечки реплики - как прозвучали и что это, в порядке речи."""
    said = _plain(text, wake_words)
    found = [(place, saying) for saying in sayings() if (place := saying.find(said)) is not None]
    return [(word, saying) for (_, word), saying in sorted(found, key=lambda each: each[0][0])]


def _told(found: Sequence[Tuple[str, Saying]], manner: bool) -> str:
    return "; ".join(f"«{word}» - {saying.what}" + (f" (как ответить: {saying.manner})" if manner else "")
                     for word, saying in found[:MOST_SAID])


def _in_fashion(seed: int) -> str:
    """Несколько словечек из разных мест файла; другой разговор - другие."""
    rows = sayings()
    picked = [rows[(seed + step * (len(rows) // MOST_TRENDS)) % len(rows)] for step in range(MOST_TRENDS)]
    return "; ".join(f"«{saying.name}» - {saying.what}" for saying in picked)


def note(text: str, past: Sequence[Any], agent: str, wake_words: Optional[Sequence[str]] = None) -> str:
    """Пометка к реплике ``text`` Личности; ``past`` - окно прошлых ходов (``turn_log.WindowEntry``). Словечек нет, а также в чате и
    ТАРСе, где говорит взрослый, - пусто."""
    if agent != kn.AGENTS[0]:
        return ""
    said = _plain(text, wake_words)
    asks_meaning = _MEANING.search(said) is not None
    found = heard(text, wake_words)
    if not found and asks_meaning:  # «а что это значит?» - о том, что прозвучало только что
        found = next(filter(None, (heard(entry.text(), wake_words) for entry in reversed(past[-RECENT:]))), [])
    if found:
        return (MEANING_NOTE if asks_meaning else NOTE).format(sayings=_told(found, manner=not asks_meaning))
    return TRENDS_NOTE.format(sayings=_in_fashion(len(said) + len(past))) if _TRENDS.search(said) else ""


__all__ = ["Saying", "heard", "note", "parsed", "sayings"]
