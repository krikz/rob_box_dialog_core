"""Где робот на карте (``robot_pose``) - по нему он возвращается туда, откуда его послали (ADR-0165 §9.6, ``way_back``)."""

import asyncio
import json
import math
from types import SimpleNamespace

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import ToolCall
from rob_box_dialog.session import Session
from rob_box_dialog.way_back import WayBack
from rob_box_dialog_host.dialog_v2_ports import V2Ports
from rob_box_dialog_host.robot_pose import FRESH_S, NOT_LOCALIZED, RobotPose, yaw
from rob_box_dialog_host.waypoint_registry import WaypointRegistry

HERE = (4.5, 1.5, 0.7)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_the_pose_is_known_while_the_topic_speaks():
    clock = Clock()
    pose = RobotPose(clock)
    assert pose.spot() is None, "сообщений не было"
    pose.feed(*HERE)
    clock.now += FRESH_S
    assert pose.spot() == HERE
    clock.now += 0.1
    assert pose.spot() is None, "тема молчит дольше FRESH_S"


@pytest.mark.parametrize("message", [(*HERE, NOT_LOCALIZED), (math.nan, 1.5, 0.7), (4.5, math.inf, 0.7)],
                         ids=["not_localized", "nan", "inf"])
def test_a_pose_that_says_nothing_takes_the_old_one_away(message):
    pose = RobotPose(Clock())
    pose.feed(*HERE)
    pose.feed(*message)
    assert pose.spot() is None


@pytest.mark.parametrize("angle", [0.0, 0.7, -1.2, 3.1])
def test_the_heading_is_read_from_the_quaternion(angle):
    assert yaw(0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)) == pytest.approx(angle)


def test_the_map_keeps_its_name_while_the_topic_is_silent():
    """По имени карты прежние координаты узнаются чужими: сменили карту - возвращаться некуда."""
    maps = WaypointRegistry(Clock())
    assert maps.map_name() == ""
    maps.feed(json.dumps({"version": 1, "map": "этаж полный", "waypoints": [{"name": "холл"}]}))
    maps.feed("не JSON")
    maps.feed(json.dumps({"version": 1, "map": "", "waypoints": []}))
    assert maps.map_name() == "этаж полный"
    maps.feed(json.dumps({"version": 1, "map": "двор", "waypoints": []}))
    assert maps.map_name() == "двор", "точек на карте ещё нет, а карта уже другая"


def test_the_robot_is_sent_there_by_coordinates_and_answers_with_the_name():
    """Точки «точка старта» на карте нет: владельцу поездка уходит по координатам, а итог зовёт место именем."""
    calls = []

    class Tools:
        async def execute(self, call):
            calls.append((call.name, dict(call.arguments)))
            data = {"outcome": "succeeded", "arrival": kn.NAV_ARRIVED, "target": "(4.5, 1.5)"}
            return SimpleNamespace(data=data, is_error=False, content="")

    ports = V2Ports(None, None, None, Tools(), way_back=WayBack(lambda: HERE))
    trip = ToolCall(kn.TRIP_OFFER_TOOL, {kn.WAYPOINT_ARG: kn.BACK_PLACE}, spot=HERE)

    [result] = asyncio.run(ports.execute([trip], Session("personality").snapshot, "t1"))

    assert calls == [("navigate_to_coordinates", {"x": 4.5, "y": 1.5, "theta": 0.7})]
    assert (result.tool, result.status, result.data["target"]) == (kn.TRIP_OFFER_TOOL, "done", kn.BACK_PLACE)
    assert ports.way_back.known() and V2Ports(None, None, None, None).way_back is None
