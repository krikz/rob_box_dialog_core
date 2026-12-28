"""«Покажи карту» - снимок карты робота тулом ``camera_photo`` (камера ``map``): зовёт код, модель не зовётся.

Раньше на эти слова модель видела только тулы картографии и могла начать снимать новую карту.
"""

import asyncio
import json

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import map_photo
from rob_box_dialog.address import SOURCE_TELEGRAM, VOICE, Addressed
from rob_box_dialog.chats import PHOTO_KIND, ChatPorts
from rob_box_dialog.execute import ActionResult
from rob_box_dialog.owners import OWNERS
from rob_box_dialog.session import Session
from rob_box_dialog.turn import settle
from stop_stand import Ports, engine_for, words

PHOTO = kn.CAMERA_PHOTO_TOOL
MAP_SHOT = {"id": "map", "photo_id": "map", "photo_kind": kn.CAMERA_PHOTO_KIND, "caption": "🗺 Карта"}


@pytest.mark.parametrize("text", [
    "покажи карту", "Покажи карту.", "пришли мне карту", "скинь карту мастерской", "покажи, пожалуйста, карту", "дай карту",
    "карту покажи", "пришли мне свою карту", "где ты на карте?", "покажи, где ты на карте", "покажи на карте, где ты",
    "где ты сейчас на карте",
])
def test_the_whole_phrase_asks_for_the_map(text):
    assert map_photo.order(text) == {"camera": map_photo.MAP}


@pytest.mark.parametrize("text", [
    "покажи на карте, где столовая", "где ты", "где столовая на карте", "начни строить карту", "покажи карту и скажи, где ты",
    "сохрани карту",
    "покажи комнату", "пришли фото", "",
])
def test_other_phrases_are_not_it(text):
    assert map_photo.order(text) is None


class MapPorts(Ports):
    """``camera_photo`` отвечает, как у робота: из чата - снимок карты с подписью."""

    def __init__(self, answers):
        super().__init__(answers)
        self.calls = []

    async def execute(self, actions, snapshot, turn_id):
        out = []
        for n, call in enumerate(actions):
            self.calls.append((call.tool, dict(call.args)))
            data = dict(MAP_SHOT) if call.args.get("camera") == map_photo.MAP else {"id": "front"}
            out.append(ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, call.tool, kn.TOOL_CLASSES[call.tool], "done", None, data))
        return out


def in_chat(ports, text):
    sent = []

    async def main():
        robot = ChatPorts(ports, 7, lambda ref, line, speech_id, **more: sent.append((more.get("kind", ""), line)), lambda row: None)
        engine = engine_for(robot, Session(kn.TEXT_CHANNEL_AGENT, owners=OWNERS))
        await engine.run(Addressed(text, SOURCE_TELEGRAM))
        await settle(engine)

    asyncio.run(main())
    return [(kind, json.loads(line) if kind == PHOTO_KIND else line) for kind, line in sent if kind in ("", PHOTO_KIND)]


def test_the_map_goes_to_the_chat_by_the_code():
    ports = MapPorts([])
    sent = in_chat(ports, "покажи карту")
    assert ports.calls == [(PHOTO, {"camera": "map"})] and ports.asked == []
    assert sent == [(PHOTO_KIND, {"id": "map", "caption": "🗺 Карта", "kind": kn.CAMERA_PHOTO_KIND})]


def test_aloud_the_map_goes_to_the_owner_and_the_robot_is_silent():
    """Вслух снимок уходит хозяину; дошёл ли он, скажет бот (``camera_photo`` у робота)."""
    ports = MapPorts([])

    async def main():
        engine = engine_for(ports, Session("personality", owners=OWNERS))
        await engine.run(Addressed("покажи карту", VOICE))
        await settle(engine)

    asyncio.run(main())
    assert ports.calls == [(PHOTO, {"camera": "map"})] and ports.asked == []


def test_a_longer_request_goes_to_the_model():
    ports = MapPorts([words("Сейчас покажу.")])
    in_chat(ports, "покажи карту и скажи, где ты")
    assert len(ports.asked) == 1
