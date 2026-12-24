"""Кличка человека в данных модели - только для рассказа О нём (ADR-0164 §4.1, решение владельца 23.10).

Робот даёт безымянным голосам и лицам клички («Бородач в синем») и зовёт ими людей, когда рассказывает о них кому-то
другому; самому человеку его кличка не говорится. Отделяет одно от другого структура, а не совет промпта: в снимке хода
и исходах тулов кличка лежит под своим ключом ``knowledge.ABOUT_ONLY_FIELD`` - ``{"about_only": {"nickname": …}}`` - и
никогда рядом с ``name`` как второе имя. Формат знает только этот модуль:

* :func:`about_only` - часть записи о человеке с его кличкой; клички нет - нет и ключа;
* :func:`nickname_of` - кличка из записи обратно (журнал смены, автор подхваченной фразы);
* :func:`nicknames` - все клички, которые модель видела в данных хода: в обращение их не пускает ``foreign_name``
  (``turn.foreign_nicknames``).

Чистый модуль.
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, Mapping, Tuple

from rob_box_dialog import knowledge as kn

_NICKNAME = "nickname"


def about_only(nickname: Any) -> Dict[str, Dict[str, str]]:
    """``{"about_only": {"nickname": кличка}}`` для записи о человеке (``{**запись, **about_only(кличка)}``); клички
    нет - пусто."""
    text = " ".join(str(nickname or "").split())
    return {kn.ABOUT_ONLY_FIELD: {_NICKNAME: text}} if text else {}


def nickname_of(entry: Any) -> str:
    """Кличка из записи о человеке (:func:`about_only`) или ``""``: её нет, запись пустая или не запись."""
    block = entry.get(kn.ABOUT_ONLY_FIELD) if isinstance(entry, Mapping) else None
    return str(block.get(_NICKNAME) or "") if isinstance(block, Mapping) else ""


def nicknames(*values: Any) -> Tuple[str, ...]:
    """Клички из данных модели на любой глубине (лица кадра, исходы тулов, фразы бэклога) - по порядку, без повторов."""
    return tuple(dict.fromkeys(nickname for value in values for nickname in _walk(value)))


def _walk(value: Any) -> Iterator[str]:
    if isinstance(value, Mapping):
        nickname = nickname_of(value)
        if nickname:
            yield nickname
        value = tuple(value.values())
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk(item)


__all__ = ["about_only", "nickname_of", "nicknames"]
