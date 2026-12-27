"""«Добавь музыку» посреди сказки — подложка кодом, текст не трогается (``backing_ask``, ``turn.back_performance``).

Живой робот 26.12.2026, 03:36–03:45 UTC: на эту просьбу модель 11 раз из 11 прислала сказку заново, и недочитанное
заменилось. rob_box_project#993.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.backing_ask import backing_asked
from rob_box_dialog.command import Command, Performance
from rob_box_dialog.session import MusicStateRef, Session
from rob_box_dialog.turn import BACKED_BY_CODE, Answer, TurnEngine

TALE = Performance("tale", ("Жил в гараже енот Гриша.", "Ночью он чинил роботов.", "Однажды к нему пришёл робот Паша."))


@pytest.mark.parametrize("text, kind, backing", [
    ("добавь музыку", "tale", "calm"),
    ("добавь музыку", "rap", "beat"),
    ("а добавь ещё немного музыки", "poem", "calm"),
    ("добавь бит", "tale", "beat"),
    ("добавь тихую музыку под сказку", "tale", "calm"),
    ("добавь какую нибудь спокойную музыку", "song", "calm"),
    ("включи музыку фоном", "tale", "calm"),
    ("поставь фоновую музыку", "tale", "calm"),
])
def test_the_backing_is_named_by_the_words_or_by_the_kind(text, kind, backing):
    assert backing_asked(text, kind) == backing


@pytest.mark.parametrize("text", [
    "", "музыку", "добавь", "включи музыку", "давай музыку", "добавь музыку повеселее", "добавь калинку фоном",
    "включи калинку", "добавь куплет", "добавь баса", "добавь музыку и героя", "не добавляй музыку",
])
def test_other_requests_are_left_to_the_model(text):
    assert backing_asked(text, "tale") == ""


# --- ход ------------------------------------------------------------------------------------------------------------


class Ports:
    """Записывающий транспорт: выступление берёт владелец и держит его «идёт»."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked, self.performed, self.said = [], [], []

    async def ask(self, messages, tools, timeout_s):
        self.asked.append(messages[-1]["content"])
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        raise AssertionError("действий здесь нет")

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
        self.performed.append((perf.kind, len(perf.segments), perf.backing))
        return {"status": "done" if len(self.performed) > 1 else "pending"}


def _run(ports, *texts, music=None):
    engine = TurnEngine(Session("personality"), ports, system_prompt="Ты робот.")

    async def talk():
        done = None
        for at, text in enumerate(texts):
            if at and music is not None:
                snapshot = engine.session.snapshot
                engine.session._snap = snapshot.__class__(**{**vars(snapshot), "music": MusicStateRef(music)})
            done = await engine.run(Addressed(text, VOICE))
        return done

    return asyncio.run(talk())


def _tale():
    return Answer(Command(perform=TALE), "deepseek")


def test_the_tale_goes_on_and_only_the_music_is_asked():
    ports = Ports(_tale())
    done = _run(ports, "расскажи сказку про енота", "добавь музыку")
    assert ports.performed == [("tale", 3, "none"), ("tale", 0, "calm")]
    assert len(ports.asked) == 1 and ports.said == []
    assert (done.stage, done.status, done.reason, done.llm_calls) == ("done", "finished", BACKED_BY_CODE, 0)


def test_without_a_performance_the_phrase_goes_to_the_model():
    ports = Ports(Answer(Command(speech="Какую музыку?"), "deepseek"))
    _run(ports, "добавь музыку")
    assert len(ports.asked) == 1 and ports.performed == []


def test_music_that_already_plays_is_the_business_of_the_model():
    ports = Ports(_tale(), Answer(Command(speech="Музыка уже играет."), "deepseek"))
    _run(ports, "расскажи сказку про енота", "добавь музыку", music="playing")
    assert len(ports.asked) == 2 and len(ports.performed) == 1


def test_every_backing_is_known_to_the_player():
    assert {backing_asked("добавь музыку", kind) for kind in kn.PERFORM_KINDS} <= set(kn.PERFORM_BACKING_MOODS)
