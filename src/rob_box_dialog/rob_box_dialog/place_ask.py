"""Человек называет место, где стоит робот: «это кухня», «тут у нас спальня», «запомни, здесь детская».

Так комнаты называют по дороге, пока робот снимает карту. Слов «запомни это место» здесь нет, поэтому тул ``save_waypoint`` в срез
не попадал, а «запомни, это кухня» код записывал как факт о человеке (``fact_dictation``).
"""

from __future__ import annotations

from rob_box_dialog import knowledge as kn
from rob_box_dialog.words import name_tokens


def names_place(text: str) -> bool:
    """«Это», «здесь» или «тут» и сразу за ним слово места: «вот это у нас кухня». «Это на кухне», «кто тут, повар?» и вопрос «это
    кухня?» места не называют."""
    said = name_tokens(text)
    here = next((number for number, word in enumerate(said) if word in kn.PLACE_HERE_FORMS), None)
    if here is None or "?" in text or set(said[:here]) & kn.PLACE_NOT_NAMED:
        return False
    named = next((word for word in said[here + 1:] if word not in kn.PLACE_FILLER), "")
    return named in kn.PLACE_FORMS or named.startswith(kn.PLACE_STEMS)
