"""Известные темы сета — одно место (решение Шифу 29.10, #3845 #4217): из них и слов реплики чойсер выбирает тему.

Шифу (Telegram 29.10 05:30 UTC): «мусорной темы не должно быть, можно из запроса пользователя сгенрить промт для
чойсера в чойсере пусть будут все слова из запроса плюс все известные темы что есть, и он по идее не ошибётся».

Известная тема — то, у чего есть опора в коде, а не только звучание слова:

* знание — :data:`knowledge.KNOWN_THEMES` (строки ``THEMES``/``GEN_THEME_TAGS``) и вселенные ``UNIVERSES``;
* кэш библиотеки — темы, под которые треки уже заказаны (``CacheTrack.theme``); с меткой темы знания
  (``source.theme_tags``) — это она и есть.

Чистый пакет (без сети): кэш приходит готовым списком ``CacheTrack``. Называет ли текст известную тему — те же
правила, что у кэша сета (``source.theme_fit``, ``theme_tags``), строки таблицы тем (``theme.match_row``) и вселенных
(``universes.universe_of``): выбранная известная тема берёт из кэша ровно те треки, что считает «по теме» сет.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import Dict, List, Sequence, Tuple

from . import knowledge as kn
from .set_image import title_work
from .source import CacheTrack, theme_fit, theme_stems, theme_tags
from .theme import match_row
from .universes import universe_of

KNOWLEDGE = "knowledge"
UNIVERSE = "universe"
CACHE = "cache"


@dataclass(frozen=True)
class KnownTheme:
    """Известная тема: ``name`` — тема сета словами (её получит сет), ``tags`` — её метка (``source.theme_tags``),
    ``source`` — откуда известна, ``tracks`` — сколько инструменталов кэша заказано под тему с этой меткой."""

    name: str
    tags: str
    source: str
    tracks: int = 0


def _cache_themes(cache: Sequence[CacheTrack]) -> List[KnownTheme]:
    """Темы, под которые заказаны инструменталы кэша: больше треков — раньше. Названа одна тема по-разному («звёзды»,
    «далёкий космос») — имя берётся самое частое."""
    names: Dict[str, Counter] = {}
    for track in cache:
        tags = theme_tags(track.theme) if track.kind == "instrumental" else ""
        if tags:
            names.setdefault(tags, Counter())[track.theme] += 1
    themes = [KnownTheme(said.most_common(1)[0][0], tags, CACHE, sum(said.values())) for tags, said in names.items()]
    return sorted(themes, key=lambda theme: -theme.tracks)


def known_themes(cache: Sequence[CacheTrack] = ()) -> Tuple[KnownTheme, ...]:
    """Известные темы: вселенные (точнее строк таблицы), темы знания, затем темы кэша (не больше
    ``KNOWN_THEMES_CACHE_MAX``). Тема кэша с меткой темы знания — эта тема знания: растёт её счётчик треков."""
    out: Dict[str, KnownTheme] = {}
    for universe in kn.UNIVERSES.values():
        out.setdefault(universe.theme, KnownTheme(universe.theme, theme_tags(universe.theme), UNIVERSE))
    for name in kn.KNOWN_THEMES:
        out.setdefault(name, KnownTheme(name, theme_tags(name), KNOWLEDGE))
    for ordered in _cache_themes(cache)[:kn.KNOWN_THEMES_CACHE_MAX]:
        same = [name for name, theme in out.items() if theme.tags == ordered.tags]
        for name in same:
            out[name] = replace(out[name], tracks=ordered.tracks)
        if not same:
            out[ordered.name] = ordered
    return tuple(out.values())


def names_known(theme: KnownTheme, said: str) -> bool:
    """Текст ``said`` называет известную тему: вселенная — её алиас; тема знания — та же строка таблицы тем или та же
    метка; тема кэша — треки, заказанные под неё, кэш сета счёл бы «по теме» ``said`` (``theme_fit ≥ THEME_FIT_MIN``).
    Тему «артист — произведение» называют целиком или одним произведением: другой фильм того же артиста — не она."""
    if not theme_stems(said) and universe_of(said) is None:
        return False  # «рок», «да»: слов темы нет — темы не называют (короткое слово не ищется подстрокой)
    if theme.source == UNIVERSE:
        return universe_of(said) is not None and universe_of(said) == universe_of(theme.name)
    if theme.source == KNOWLEDGE:
        row = match_row(theme.name)
        return theme_tags(said) == theme.tags or (row is not None and match_row(said) == row)
    work = title_work(theme.name)
    if work != theme.name:
        return theme_tags(said) in (theme.tags, theme_tags(work))
    return theme_fit(theme_tags(said), CacheTrack("", theme.name, prompt=theme.tags)) >= kn.THEME_FIT_MIN


def covers_all(theme: KnownTheme, said: str) -> bool:
    """Тема покрывает все слова ``said``: для кэша и заказа это одна тема (та же метка) или каждая основа слов ``said``
    есть в названии и метке темы."""
    stems = theme_stems(said)
    return bool(stems) and (theme_tags(said) == theme.tags or stems <= theme_stems(f"{theme.name} {theme.tags}"))


__all__ = ["CACHE", "KNOWLEDGE", "KnownTheme", "UNIVERSE", "covers_all", "known_themes", "names_known"]
