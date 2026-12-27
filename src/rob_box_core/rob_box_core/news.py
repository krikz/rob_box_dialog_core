"""Новости — из ленты, а не из выдачи поиска.

27.12.2026 на «какие новости» колонка пересказала сводку за 9 ноября: свежее у поиска не нашлось. Просьба о новостях вообще
или об одной из тем (:data:`FEEDS`) узнаётся по словам и берётся из RSS; о другом («новости Илона Маска») ищут, как всё
остальное. Чистый модуль: сеть даёт тот, кто зовёт (:data:`Fetch`).
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta
from typing import Callable, Dict, FrozenSet, List, NamedTuple, Optional, Tuple
from xml.etree import ElementTree

#: Адрес → байты ответа; не вышло — исключение.
Fetch = Callable[[str], bytes]


class Feed(NamedTuple):
    """Лента: начала слов, которыми о ней просят, чья она и где."""

    words: Tuple[str, ...]
    source: str
    url: str


#: Темы — по порядку: хоккей раньше спорта. Последняя — новости вообще.
FEEDS: Tuple[Feed, ...] = (
    Feed(("хокке", "нхл", "кхл"), "Чемпионат", "https://www.championat.com/rss/news/hockey/"),
    Feed(("футбол",), "Чемпионат", "https://www.championat.com/rss/news/football/"),
    Feed(("спорт",), "Чемпионат", "https://www.championat.com/rss/news/"),
    Feed(("наук", "научн", "техник", "технолог"), "Лента.ру", "https://lenta.ru/rss/news/science"),
    Feed(("культур", "кино", "музык"), "Лента.ру", "https://lenta.ru/rss/news/culture"),
    Feed(("экономик", "экономич", "финанс"), "Лента.ру", "https://lenta.ru/rss/news/economics"),
    Feed((), "Интерфакс", "https://www.interfax.ru/rss.asp"),
)
#: Старше — уже не новость.
FRESH = timedelta(days=2)
#: Сводка редакции («Что случилось этой ночью») — первой: в ней главное, остальное идёт по времени.
DIGEST = "что случилось"

_WORD = re.compile(r"[a-zа-яё]+", re.IGNORECASE)
_ABOUT = ("новост",)
_HAPPENED: FrozenSet[str] = frozenset(("случилось", "произошло", "происходит", "нового"))
#: Слова, с которыми новости — вообще: какие, где и за когда.
_ANY = ("новост", "сегодня", "вчера", "сейчас", "главн", "последн", "свеж", "важн", "мир", "росси", "стран", "день", "дня",
        "дни", "утр", "вечер", "ноч", "час", "недел", "сводк", "лент", "событи", "кратк", "коротк", "топ", "январ", "феврал",
        "март", "апрел", "мая", "май", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр", "год", "какие", "расскаж",
        "интерфакс", "тасс", "риа", "news", "today", "latest", "russia", "world", "breaking")
_SMALL: FrozenSet[str] = frozenset("что в во на за и о об по из к с со это этой этот этого там рф the of in".split())


def asked(query: str) -> Optional[Feed]:
    """Лента, о которой запрос: «новости хоккея», «новости сегодня главное». Не о новостях или о чём-то одном — ``None``."""
    words = [word.lower().replace("ё", "е") for word in _WORD.findall(query or "")]
    if not (any(word.startswith(_ABOUT) for word in words) or ("что" in words and _HAPPENED & set(words))):
        return None
    left = [word for word in words if word not in _SMALL | _HAPPENED and not word.startswith(_ANY)]
    if not left:
        return FEEDS[-1]
    return next((feed for feed in FEEDS[:-1] if all(word.startswith(feed.words) for word in left)), None)


def rows(feed: Feed, fetch: Fetch, now: datetime, count: int) -> List[Dict[str, str]]:
    """Свежее из ленты строками выдачи поиска: сводка, если есть, и дальше по времени. Свежего нет — ``ValueError``."""
    from email.utils import parsedate_to_datetime  # тянет socket, а узнать вопрос (``asked``) можно и без сети

    found = []
    for item in ElementTree.fromstring(fetch(feed.url)).iter("item"):
        title, when = _text(item, "title"), parsedate_to_datetime(_text(item, "pubDate"))
        if title and now - when < FRESH:
            found.append((not title.lower().startswith(DIGEST), when, title, _text(item, "description"), _text(item, "link")))
    if not found:
        raise ValueError(f"{feed.source}: свежего в ленте нет")
    found.sort(key=lambda row: (row[0], -row[1].timestamp()))
    return [{"title": f"{when:%d.%m %H:%M}, {feed.source}: {title}", "body": about or title, "url": link}
            for _late, when, title, about, link in found[:count]]


def _text(item: ElementTree.Element, tag: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>|<!\[CDATA\[|\]\]>", "", item.findtext(tag) or "")).strip()


__all__ = ["DIGEST", "FEEDS", "FRESH", "Feed", "Fetch", "asked", "rows"]
