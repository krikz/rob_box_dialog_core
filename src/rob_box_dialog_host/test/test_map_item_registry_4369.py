"""Клички предметов карты для хода (rob_box_project#4369).

Хост читает тему ``/map_layer/items`` в :class:`MapItemRegistry`, ход берёт клички портом ``V2Ports.map_items``: «как
там Барсик?» открывает тулы предметов, хотя слова «диван» в просьбе нет (``tools_view.map_item_tools``).
"""

import json

import pytest

from rob_box_dialog_host import latched_registry
from rob_box_dialog_host.dialog_v2_ports import V2Ports
from rob_box_dialog_host.map_item_registry import TOPIC, MapItemRegistry, parse
from rob_box_dialog_host.people_registry import PeopleRegistry

DAY_S = 24 * 3600.0


def _item(item_id, nickname="", former=(), state="confirmed"):
    return {"item_id": item_id, "class_name": "couch", "state": state, "x": 1.0, "y": 2.0,
            "portrait": {"features": ["красный"], "nickname": nickname, "former": list(former)}}


def _message(*items):
    feed = {"v": 1, "t": 1.0, "map": "place-masterskaja", "collecting": True, "why": "", "wanted": []}
    return json.dumps({**feed, "items": list(items)}, ensure_ascii=False)


#: Диван переименовал человек (был «Рыжик»), второй предмет ещё без клички, третий пропал.
MESSAGE = _message(_item("couch-1", "Барсик", ("Рыжик",)), _item("couch-2"), _item("couch-3", "Огонёк", state="gone"))
NAMES = ("Барсик", "Рыжик", "Огонёк")


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_the_message_of_the_layer_gives_nicknames_new_and_former():
    """Прежняя кличка и кличка пропавшего предмета - тоже слова, по которым спрашивают."""
    assert TOPIC == "/map_layer/items"
    assert parse(MESSAGE) == NAMES


def test_a_nickname_is_given_once():
    assert parse(_message(_item("couch-1", "Барсик", ("Рыжик", "Барсик")), _item("bed-1", "Рыжик"))) == ("Барсик",
                                                                                                         "Рыжик")


@pytest.mark.parametrize("text", [
    _message(), _message(_item("couch-1"), _item("couch-2", "  ", ("",))),
    json.dumps({"v": 1, "items": [{"item_id": "couch-1"}, {"portrait": None}, "диван", None]}),
    json.dumps({"v": 1, "items": [{"portrait": {"nickname": None, "former": "Рыжик"}}]}),
    json.dumps({"v": 1, "items": None}), json.dumps(["Барсик"]), "не JSON", "", None,
], ids=["no_items", "no_nicknames", "no_portraits", "broken_portrait", "null_items", "not_object", "not_json", "empty",
        "none"])
def test_what_the_registry_does_not_know(text):
    assert parse(text) is None


def test_the_nicknames_do_not_grow_old():
    """Слой карты публикует предметы только при изменении: сутки тишины - та же мебель. Тема людей повторяется раз в
    5 с, поэтому у её реестра срок прежний."""
    clock = Clock()
    items = MapItemRegistry(clock)
    people = PeopleRegistry(clock)
    assert items.names() is None, "сообщений ещё не было"
    items.feed(MESSAGE)
    people.feed(json.dumps({"version": 1, "people": [{"name": "Максим", "aliases": []}]}, ensure_ascii=False))
    clock.now += latched_registry.STALE_S + 1
    assert items.names() == NAMES and people.names() is None
    clock.now += DAY_S
    assert items.names() == NAMES


def test_the_last_message_is_the_truth():
    items = MapItemRegistry(Clock())
    items.feed(MESSAGE)
    items.feed(_message(_item("couch-1", "Мурзик", ("Барсик",))))
    assert items.names() == ("Мурзик", "Барсик")
    items.feed("не JSON")
    assert items.names() is None, "неразобранное - «не знаю», а не прежний список"


def test_the_port_gives_the_nicknames_of_the_host():
    items = MapItemRegistry(Clock())
    items.feed(MESSAGE)
    assert V2Ports(None, None, None, None, map_items=items.names).map_items() == NAMES
    assert V2Ports(None, None, None, None).map_items() is None, "хост без темы - не знает"
