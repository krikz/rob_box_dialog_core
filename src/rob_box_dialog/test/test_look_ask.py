"""«Кого ты видишь?» - робот смотрит на каждый такой вопрос, а не повторяет прошлый ответ."""

import asyncio
import json

import pytest

from robot_wake_fixture import ROBOT_WAKE

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import Backlog, Heard, decide
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.look_ask import TOOL, looks
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine

LITVIN = {"vision_context": "в кадре: лицо «Литвин» ~1.0 м", "faces": [{"id": "test-face", "name": "Литвин", "distance_m": 1.0, "age_s": 0.5}]}
NOBODY = {"vision_context": "в кадре: чемодан ~0.7 м", "faces": []}


@pytest.mark.parametrize("text", [
    "кого ты сейчас видишь", "что ты видишь?", "ты меня видишь?", "видишь кого-нибудь?", "а Литвина ты видишь?", "сколько людей ты видишь",
    "кто перед тобой?", "что стоит перед тобой", "кто здесь", "кто рядом", "сколько нас тут", "кто в кадре", "кто сейчас в мастерской", "что вокруг",
    "осмотрись и скажи, что видишь", "посмотри вокруг",
])
def test_he_is_asked_what_is_in_front_of_him(text):
    assert looks(text)


@pytest.mark.parametrize("text", [
    "", "как видишь, всё в порядке", "вот видишь", "если видишь кошку, полай", "когда увидишь Машу, передай ей привет", "кого ты видел утром",
    "как ты видишь в темноте", "хорошо ли ты видишь", "кто здесь главный", "кто такой Гагарин", "встань рядом со мной", "что тут написано", "что нового",
    "а теперь?", "посмотри ещё раз",
])
def test_other_phrases_are_left_to_the_model(text):
    assert not looks(text)


@pytest.mark.parametrize("text, about_the_same", [
    ("а теперь?", True), ("а сейчас кого", True), ("посмотри ещё раз", True), ("точно?", True), ("а теперь спой", False), ("сейчас приду", False)])
def test_a_short_question_after_a_look_asks_to_look_again(text, about_the_same):
    assert looks(text, again=True) is about_the_same


class Ports:
    """Записывающий транспорт хода; ``seen`` - что робот видит в этом ходе и в следующих."""

    def __init__(self, *seen):
        self.seen, self.asked, self.executed, self.said = list(seen), [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append([message["content"] for message in messages if isinstance(message, dict)])
        return Answer(Command(speech=f"Ответ {len(self.asked)}."), "stub")

    async def execute(self, actions, snapshot, turn_id):
        self.executed += [action.tool for action in actions]
        return [ActionResult(f"{turn_id}/{n}", snapshot.epoch, snapshot.agent, action.tool, kn.TOOL_CLASSES[action.tool], "done", None, self.seen.pop(0))
                for n, action in enumerate(actions)]

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return f"sp{len(self.said)}"

    def stage(self, *args, **kwargs):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how, keep_backing=False):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return None


def _talk(ports, *phrases, owners=("speech", "perception")):
    """Разговор: фразы одна за другой одному и тому же движку; часы идут по секунде на вопрос."""
    now = [100.0]
    engine = TurnEngine(Session("personality", owners=owners), ports, system_prompt="Ты робот.", clock=lambda: now[0])
    done = []
    for text, pause in phrases:
        now[0] += pause
        heard = Heard(text=text, t=now[0], source="respeaker", doa_deg=None, person_ref="", voice_s=0.0, faces=frozenset())
        done.append(asyncio.run(engine.run(decide(heard, Backlog(), list(ROBOT_WAKE)))))
    return done


def _shown(request):
    row, = json.loads(request[-1])[kn.QUERY_RESULTS_FIELD]
    return row["data"]


def test_the_second_question_gets_a_second_look():
    """Робот 28.12.2026: Литвина отвернули, а робот ещё трижды сказал «Вижу Литвина»."""
    ports = Ports(LITVIN, NOBODY, NOBODY)
    done = _talk(ports, ("робот кого ты сейчас видишь", 1), ("робот кого ты сейчас видишь", 20), ("робот а теперь", 20))
    assert ports.executed == [TOOL] * 3 and [turn.llm_calls for turn in done] == [1, 1, 1]
    assert [_shown(request)["faces"] for request in ports.asked] == [LITVIN["faces"], [], []]


def test_long_after_the_look_a_short_question_is_about_something_else():
    ports = Ports(LITVIN)
    _talk(ports, ("робот кого ты видишь", 1), ("робот а теперь", 600))
    assert ports.executed == [TOOL]


def test_without_eyes_the_model_answers_by_itself():
    ports = Ports()
    _talk(ports, ("робот кого ты видишь", 1), owners=("speech",))
    assert ports.executed == [] and len(ports.asked) == 1


def test_the_first_request_for_the_prefetched_look_replays_data_not_the_camera():
    class WantsToLook(Ports):
        async def ask(self, messages, tools, timeout_s):
            answer = await super().ask(messages, tools, timeout_s)
            if len(self.asked) == 1:
                return Answer(Command(actions=(ToolCall(TOOL),)), "stub")
            return answer

    ports = WantsToLook(LITVIN)
    _talk(ports, ("робот кого ты видишь", 1))
    assert ports.executed == [TOOL] and ports.said == ["Ответ 2."]
    assert [_shown(request)["faces"] for request in ports.asked] == [LITVIN["faces"]] * 2


def test_after_a_change_of_subject_now_is_not_about_the_camera():
    ports = Ports(LITVIN)
    _talk(ports, ("робот кого ты видишь", 1), ("робот расскажи шутку", 2), ("робот а теперь", 2))
    assert ports.executed == [TOOL]
