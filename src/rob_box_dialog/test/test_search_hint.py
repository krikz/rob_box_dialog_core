"""«Сейчас поищу.», пока робот ищет в интернете, а не шесть секунд тишины.

28.12.2026, набор №39: «найди в интернете, кто сейчас чемпион мира по шахматам» - поиск 1,5 с, ответ модели по найденному
ещё 2 с, и от просьбы до первого слова 6,5 с робот молчал: промежуточная фраза хода звучит на шестой секунде. Колонка в
такой паузе говорит «сейчас поищу», и товарищ Шифу велел роботу так же. Прогноз и курс из-под руки приходят за
миллисекунды - перед ними фразы нет.

LLM нет: ответы модели - заготовки, поиск отвечает с задержкой.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, ToolCall
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine
from test_identity_ask_a29 import Ports

SEARCH = ToolCall(kn.SEARCH_TOOL, {"query": "чемпион мира по шахматам"})
FOUND = "Чемпион мира - Жавохир Синдаров."
AFTER_S, SEARCH_S = 0.05, 0.3


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    monkeypatch.setattr(kn, "PROGRESS_TOOL_AFTER_S", {kn.SEARCH_TOOL: AFTER_S})
    monkeypatch.setattr(kn, "PROGRESS_AFTER_S", 5.0)


class Search(Ports):
    """Поиск отвечает через ``took_s`` секунд."""

    def __init__(self, answers, took_s):
        super().__init__(answers)
        self.took_s = took_s

    async def execute(self, actions, snapshot, turn_id):
        results = await super().execute(actions, snapshot, turn_id)
        await asyncio.sleep(self.took_s)
        return results


def _said(took_s, *commands, agent="personality"):
    ports = Search([Answer(command, "deepseek") for command in commands], took_s)
    engine = TurnEngine(Session(agent), ports, system_prompt="Ты робот.")
    asyncio.run(engine.run(Addressed("Роббокс, найди в интернете, кто чемпион мира по шахматам", VOICE)))
    return ports.said


def test_the_robot_says_it_is_searching_and_then_answers():
    hint, *rest = _said(SEARCH_S, Command(actions=(SEARCH,)), Command(speech=FOUND))
    assert hint in phrases.catalog()["search.progress"]
    assert rest == [FOUND]


def test_a_quick_answer_needs_no_hint():
    assert _said(0.0, Command(actions=(SEARCH,)), Command(speech=FOUND)) == [FOUND]


def test_one_hint_per_turn_however_many_searches():
    said = _said(SEARCH_S, Command(actions=(SEARCH,)), Command(actions=(ToolCall(kn.SEARCH_TOOL, {"query": "Синдаров"}),)),
                 Command(speech=FOUND))
    assert said[-1] == FOUND and len(said) == 2


def test_the_hint_is_earlier_than_the_common_one_and_has_its_words(monkeypatch):
    monkeypatch.undo()
    assert set(kn.PROGRESS_TOOL_AFTER_S) <= set(kn.PROGRESS_TOOL_PHRASES)
    assert all(0 < after_s < 1.0 < kn.PROGRESS_AFTER_S for after_s in kn.PROGRESS_TOOL_AFTER_S.values())
    assert "search.progress" in kn.PHRASE_KEYS
