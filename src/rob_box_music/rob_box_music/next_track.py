"""«Следующий трек» словами (rob_box_project#6949): человек просит сет уйти с играющего трека сейчас.

Живой прогон 26.12: «Робот, следующий трек» под сетом — модель спросила ``get_music_state``, сказала «Следующий по плану —
«Control». Переключаюсь.», и ничего не переключилось: такого действия у робота не было.

Закрытая грамматика (ADR-0148 п.2): слова просьбы — таблица ``knowledge.NEXT_SPEECH``, служебные — те же, что у правок
играющего (``knowledge.EDIT_TOPIC``, ``LAYER_SPEECH["spare"]``); слово вне таблиц — чужое, и такую реплику читает модель:
«следующий вопрос», «смени песню на Катюшу», «давай следующую повеселее».

:func:`asks_next` — вся реплика об этом; :func:`next_route` — путь хода, когда идёт сет: заказ собирает код, модель не
нужна. Пока сет ждёт конца заказанной песни, та же просьба — «вернись к сету» (:func:`asks_back`,
``knowledge.BACK_SPEECH``): модель на неё рассказывала, что сет вернётся сам.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Mapping, Tuple

from . import knowledge as kn
from .source import _is_word, _phrase
from .track_edit import asks

#: Id пути хода «следующий трек».
NEXT_ROUTE = "next:track"
#: Слово служебное: просьбы не меняет.
_SPARE = "spare"


def _lexicon(speech: Mapping[str, Tuple[str, ...]]) -> Dict[Tuple[str, ...], str]:
    """Запись речи (слова подряд) → вид таблицы ``speech``."""
    out = {tuple(entry.split()): kind for kind, entries in speech.items() for entry in entries}
    topic = kn.EDIT_TOPIC
    for entry in (*topic.address, *topic.fillers, *topic.lead_skip, *kn.LAYER_SPEECH["spare"]):
        out.setdefault(tuple(entry.split()), _SPARE)
    return out


_NEXT = _lexicon(kn.NEXT_SPEECH)
_BACK = _lexicon({**kn.BACK_SPEECH, _SPARE: kn.BACK_SPEECH[_SPARE] + tuple(
    entry for kind in (_SPARE, "track", "music", "this") for entry in kn.NEXT_SPEECH[kind])})


def _kinds(text: str, lexicon: Mapping[Tuple[str, ...], str]) -> FrozenSet[str]:
    """Виды слов реплики по таблице ``lexicon``, длинная запись побеждает; есть чужое слово — пусто."""
    words = [token for token in _phrase(text).tokens if _is_word(token)]
    longest = max(map(len, lexicon))
    out = set()
    at = 0
    while at < len(words):
        sizes = range(min(longest, len(words) - at), 0, -1)
        size = next((size for size in sizes if tuple(words[at : at + size]) in lexicon), 0)
        if not size:
            return frozenset()
        out.add(lexicon[tuple(words[at : at + size])])
        at += size
    return frozenset(out)


def asks_next(text: str) -> bool:
    """Вся реплика — просьба включить следующий трек: «следующий», «давай следующую песню», «переключи трек», «поставь
    другую песню», «пропусти эту». Глаголу и «другой» нужен предмет: «смени», «поставь другую» бывают о другом, «ты
    следующий» — о человеке. Вопрос («какой следующий трек?») — не просьба."""
    if asks(text):
        return False
    kinds = _kinds(text, _NEXT)
    if "track" in kinds:
        return bool(kinds & {"next", "other", "leave"})
    if "vague" in kinds:
        return False
    return "next" in kinds or ("leave" in kinds and bool(kinds & {"music", "this"}))


def asks_back(text: str) -> bool:
    """Вся реплика — просьба вернуться к сету: «вернись к сету», «продолжай сет», «хватит этой песни, верни сет». Сет
    должен быть назван: «вернись» бывает о езде, «продолжай» — о рассказе."""
    return not asks(text) and {"back", "set"} <= _kinds(text, _BACK)


def next_route(text: str, in_set: bool, waits: bool = False) -> str:
    """Путь хода «следующий трек» (:data:`NEXT_ROUTE`) или «»: идёт сет, и вся реплика об этом. Без сета следующего
    трека нет — что поставить, решает модель. ``waits`` — сет ждёт конца заказанной песни: «вернись к сету» — та же
    просьба."""
    return NEXT_ROUTE if (in_set or waits) and asks_next(text) or waits and asks_back(text) else ""


__all__ = ["NEXT_ROUTE", "asks_back", "asks_next", "next_route"]
