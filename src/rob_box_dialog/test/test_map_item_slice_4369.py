"""Предметы карты в срезе тулов хода (rob_box_project#4369, ADR-0169 §2.7): «где диван?», «поезжай к Барсику».

Робот запоминает крупную неживую обстановку, мимо которой ездил, и даёт предметам клички. Тулы робота - ``map_items``
(что и где стоит), ``go_to_map_item`` (поездка к предмету), ``rename_map_item`` (кличка со слов человека),
``map_item_photo`` (снимок предмета в чат Telegram; голосу он не даётся). Открывает их слово класса или кличка рядом с
глаголом движения, вопросом, именем или просьбой показать: голые «стол» и «стул» звучат в любом разговоре. На «поезжай
к дивану» группа навигации занимает срез целиком - поездка к предмету встаёт первой.

В каталоге пакета тулы голоса скрыты (видимость - данные робота, ``ROB_BOX_TOOL_CATALOG``); здесь они видны, как и поиск
знакомого (#6157). Снимок виден чату и в каталоге пакета (``telegram_visible``).
"""

from types import SimpleNamespace

import pytest

from rob_box_core.object_classes import STATIC_CLASS_WORDS
from rob_box_dialog import knowledge as kn
from rob_box_dialog import tools_view
from rob_box_dialog import turn as turn_module
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE
from rob_box_dialog.chats import ChatPorts
from rob_box_dialog.deadline import TurnDeadline
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import available_tools, item_slice, map_item_tools
from rob_box_dialog.turn import _Turn, known_map_items, offered_tools, proposed_trips, stop_tools

ITEMS, GO, NAME, LOOK = kn.MAP_ITEMS_TOOL, kn.MAP_ITEM_TRIP_TOOL, kn.MAP_ITEM_NAME_TOOL, kn.MAP_ITEM_LOOK_TOOL
PHOTO = kn.MAP_ITEM_PHOTO_TOOL
#: Тулы предметов, что робот даёт и голосу: снимок - только чату.
SPOKEN = tuple(tool for tool in kn.MAP_ITEM_TOOLS if tool != PHOTO)
TRIP = "navigate_to_waypoint"
NICKNAMES = ("Барсик", "Рыжик", "Огонёк", "Старый Друг", "Мойдодыр", "Тёмный Рыцарь", "Соня")
#: Робот едет к дивану.
DRIVING = (SimpleNamespace(tool=GO, args={kn.MAP_ITEM_ARG: "диван"}),)


@pytest.fixture
def visible(monkeypatch):
    """Тулы предметов и поиск знакомого у агента, как у робота."""
    for module in (tools_view, turn_module):
        tools_for = module.tools_for
        monkeypatch.setattr(module, "tools_for", lambda spec, owners=None, known=tools_for:
                            (*known(spec, owners), *SPOKEN, kn.FIND_TOOL))


class Host:
    """Порты хода, что читает срез: клички предметов и поездки в пути."""

    def __init__(self, nicknames=(), trips=()):
        self.nicknames, self.trips = nicknames, trips

    def map_items(self):
        return self.nicknames or None

    def trips_in_flight(self):
        return self.trips


def slice_of(text, nicknames=NICKNAMES, trips=(), source=VOICE, session=None):
    """Тулы хода сверх всегда-видимых, по порядку."""
    session = session or Session("personality", owners=OWNERS)
    engine = SimpleNamespace(session=session, _ports=Host(nicknames, trips), chains={})
    offered = offered_tools(engine, _Turn("t1", 0, text, source, TurnDeadline(60.0)), session.snapshot, ())
    names = [tool.name for tool in offered]
    assert len(names) <= kn.TOOLS_VISIBLE_MAX and len(set(names)) == len(names)
    return [name for name in names if name not in kn.TOOLS_ALWAYS]


def chat_slice(text, nicknames=NICKNAMES):
    """Те же тулы в ходе чата Telegram (агент ``telegram``)."""
    return slice_of(text, nicknames, source=SOURCE_TELEGRAM, session=Session(kn.TEXT_CHANNEL_AGENT, owners=OWNERS))


# --- глагол движения: поездка к предмету первой ---------------------------------------------------


@pytest.mark.parametrize("text, first", [
    ("Робот, поезжай к дивану", [GO, TRIP]),
    ("Робот, подъедь к холодильнику", [GO, TRIP]),
    ("Робот, поезжай к Барсику", [GO, TRIP]),
    ("Робот, езжай к ближайшему стулу", [GO, ITEMS, LOOK, TRIP]),
    ("Робот, подъедь к дивану и назови его Барсиком", [GO, NAME, TRIP]),
])
def test_a_motion_word_with_an_item_puts_the_trip_to_the_item_first(visible, text, first):
    assert slice_of(text)[:len(first)] == first


def test_the_trip_does_not_push_out_what_else_the_person_asked_for(visible):
    assert "request_music" in slice_of("Робот, поезжай к дивану, потом включи музыку")
    assert kn.APPROACH_TOOL in slice_of("Робот, подъедь к Маше, она рядом с диваном")


def test_in_a_full_slice_the_yielding_tools_leave_in_their_order(visible):
    """Стоп робота, что стоит, уходит первым; в пути он остаётся - и стоит перед поездкой."""
    assert kn.STOP_TOOL not in slice_of("Робот, поезжай к дивану")
    assert slice_of("Робот, поезжай лучше к столу", trips=DRIVING)[:2] == [kn.STOP_TOOL, GO]
    assert slice_of("лучше к столу", trips=DRIVING)[:2] == [kn.STOP_TOOL, GO], "поправка поездки - без глагола"


# --- вопрос и имя: перечень и кличка --------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Робот, где диван?", "Робот, что стоит рядом с холодильником?", "Робот, далеко до стола?",
    "Робот, как там Барсик?", "Робот, расскажи про Барсика", "Робот, что рядом с Барсиком?",
])
def test_a_question_about_an_item_opens_the_list_the_look_and_the_trip_as_an_offer(visible, text):
    """Память карты и взгляд сейчас - рядом; поездки человек не просил, но сказать «Поехать: диван?» модель может."""
    names = slice_of(text)
    assert names[:3] == [ITEMS, NAME, LOOK]
    assert names[-2:] == [GO, TRIP]


@pytest.mark.parametrize("text", ["Робот, какая у нас мебель?", "Робот, какие предметы ты знаешь?",
                                  "Робот, что у тебя на карте?"])
def test_a_question_about_all_items_opens_the_group(visible, text):
    assert slice_of(text)[0] == ITEMS


@pytest.mark.parametrize("text", ["Робот, это мой диван, зови его Барсик", "Робот, переименуй диван в Рыжика",
                                  "Робот, какая кличка у дивана?", "Робот, стул назовём Хромоножкой"])
def test_naming_an_item_opens_the_name(visible, text):
    assert {ITEMS, NAME} <= set(slice_of(text))


def test_look_for_the_refrigerator_offers_the_trip_to_it(visible):
    """«Найди …» открывает поиск человека; холодильник им не найти, и он - не поездка, что закрывает предложение."""
    names = slice_of("Робот, найди холодильник")
    assert {ITEMS, GO, kn.FIND_TOOL} <= set(names)


# --- чего слова предмета не открывают -------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Робот, я сижу на диване", "Робот, убери со стола", "Робот, расскажи анекдот про стул", "Робот, какого цвета небо?",
    "Робот, включи музыку под сон", "Робот, спой про старую цель и другое место", "Робот, что сказал Пётр?",
])
def test_an_item_word_in_other_talk_opens_nothing(visible, text):
    assert not set(slice_of(text)) & set(kn.MAP_ITEM_TOOLS)
    assert slice_of(text) == slice_of(text, nicknames=())


@pytest.mark.parametrize("text", ["Робот, где туалет?", "Робот, поезжай в туалет"])
def test_the_name_of_a_place_is_not_an_item(visible, text):
    assert map_item_tools(text) == () and GO not in slice_of(text)


@pytest.mark.parametrize("text, opened", [
    ("Робот, как там Огонёк?", True), ("Робот, что с огоньком?", True), ("Робот, что рядом с Рыжиком?", True),
    ("Робот, что рядом со старым другом?", True), ("Робот, давно видел Тёмного Рыцаря?", True),
    ("Робот, кто у Мойдодыра?", True), ("Робот, Соню видно?", True),
    ("Робот, старый стал друг", False), ("Робот, хороший был сон", False), ("Робот, тёмный рыцарский роман", False),
])
def test_a_nickname_is_known_in_any_case_and_only_whole(text, opened):
    """Слова клички - подряд, каждое в своём падеже; «сон» короче «Сони» на окончание - другое слово."""
    assert map_item_tools(text, NICKNAMES) == ((ITEMS, PHOTO, NAME) if opened else ())
    assert map_item_tools(text) == (), "без реестра кличку не узнать"


def test_every_class_of_the_layer_has_a_word_that_opens_it():
    """Слова классов - те же, что у тула робота (сверяет тест робота); имя места («туалет») - не единственное."""
    for class_name, said in STATIC_CLASS_WORDS.items():
        assert any(map_item_tools(f"где {word}?") for word in said), class_name


# --- снимок предмета: только в чат ----------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "покажи Барсика", "покажи диван", "пришли фото дивана", "как выглядит стол на кухне?", "скинь снимок холодильника",
    "есть картинка Барсика?", "пришли снимок предмета", "покажи фотку мебели",
])
def test_the_chat_can_be_shown_an_item(visible, text):
    """Перечень рядом: «покажи Барсика» - и снимок, и где он стоит. Голосу показывать нечем - снимка у него нет."""
    names = chat_slice(text)
    assert PHOTO in names and ITEMS in names
    assert PHOTO not in slice_of(f"Робот, {text}")


def test_a_trip_and_a_photo_in_one_request(visible):
    names = chat_slice("поезжай к дивану и пришли его фото")
    assert names[0] == GO and PHOTO in names


@pytest.mark.parametrize("text", [
    "гости пришли, стульев не хватило", "вышли на улицу, а там стол", "пришли мне прогноз погоды", "я сижу на диване",
    "пришли фото Маши",
])
def test_other_talk_opens_no_photo_of_an_item(visible, text):
    """«Пришли» и «вышли» - ещё и прошедшее время: снимок открывают слова о снимке, а не о том, кто пришёл."""
    assert map_item_tools(text, NICKNAMES) == () and PHOTO not in chat_slice(text)


def test_the_chat_knows_the_nicknames_of_the_host(visible):
    """Клички у чата те же, что у Личности: реестр хоста доходит до хода через порты чата. Хост без реестра - предмет
    узнаётся словом класса, как раньше."""
    session = Session(kn.TEXT_CHANNEL_AGENT, owners=OWNERS)

    def offered(host, text):
        engine = SimpleNamespace(session=session, _ports=ChatPorts(host, 1, send=None), chains={})
        turn = _Turn("t1", 0, text, SOURCE_TELEGRAM, TurnDeadline(60.0))
        return [tool.name for tool in offered_tools(engine, turn, session.snapshot, ())]

    assert known_map_items(ChatPorts(Host(NICKNAMES), 1, send=None)) == NICKNAMES
    assert PHOTO in offered(Host(NICKNAMES), "покажи Барсика")
    for silent in (Host(), SimpleNamespace()):
        assert known_map_items(ChatPorts(silent, 1, send=None)) == ()
        assert PHOTO not in offered(silent, "покажи Барсика") and PHOTO in offered(silent, "покажи диван")


# --- где предметов нет, срез прежний --------------------------------------------------------------


@pytest.mark.parametrize("text", ["Робот, поезжай к дивану", "Робот, где диван?", "Робот, как там Барсик?",
                                  "Робот, что у тебя на карте?", "Робот, найди холодильник"])
def test_hidden_tools_change_nothing(text):
    """Робот со старым каталогом (тулы скрыты): срез - как до предметов карты."""
    snap = Session("personality", owners=OWNERS).snapshot
    turn = _Turn("t1", 0, text, VOICE, TurnDeadline(60.0))
    offered = proposed_trips(turn, stop_tools(turn, available_tools(snap, None, snap.agent, text), snap), snap)
    assert slice_of(text) == [tool.name for tool in offered if tool.name not in kn.TOOLS_ALWAYS]


def test_in_silence_and_at_a_stop_there_is_no_trip_to_an_item(visible):
    silent = Session("personality", owners=OWNERS)
    silent.push_scene("Silence", "user", ttl_s=60.0)
    assert offered_tools(SimpleNamespace(session=silent, _ports=Host(), chains={}),
                         _Turn("t1", 0, "поезжай к дивану", VOICE, TurnDeadline(60.0)), silent.snapshot, ()) == ()
    assert GO not in slice_of("поезжай к дивану", source=kn.STOP_SOURCE), "дальше везёт маршрут"


def test_the_item_slice_leaves_another_turn_alone(visible):
    snap = Session("personality", owners=OWNERS).snapshot
    offered = available_tools(snap, None, snap.agent, "Робот, который час?")
    assert item_slice(offered, (), snap) == tuple(offered)
    assert item_slice((), (GO,), snap) == ()
