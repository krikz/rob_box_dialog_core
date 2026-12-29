"""«Что ты обо мне запомнил?» - вопрос о памяти, и «я запомнил про тебя: …» в ответе - рассказ, а не запись без тула.

Марафон 29.12.2026, 19:28Z и 19:29Z: на «робот, что-то обо мне запомнил за эту ночь?» модель дважды ответила правду из
памяти, и оба раза ответ вернули как ложь (``done_claim``): второй вызов модели стоил 2,7 и 4,6 с. Дойди такой ответ до
озвучки, предложение вырезал бы ход (``fact_dictation.kept_speech``, #5864).
"""

from __future__ import annotations

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, Form, Invalid, parse, validate
from rob_box_dialog.session import Session
from rob_box_dialog.turn import Answer, TurnEngine, _Turn, command_form
from rob_box_dialog.words import asks_own_memory, asks_recall

#: Ответы модели дословно: журнал робота 29.12.2026, 19:28:45Z (MiniMax) и 19:29:23Z (DeepSeek).
FIRST = ("За эту ночь я запомнил про тебя: ты ночной инженер и механик — сам собирал мне блок питания и переделывал левый"
         " мотор. Пьёшь только зелёный чай без сахара, лук не ешь совсем, даже жареный.")
SECOND = ("За эту ночь я запомнил тебя так: ночной инженер и механик, сам собирал мне блок питания и переделывал левый"
          " мотор. Пьёшь только зелёный чай без сахара, лук не ешь совсем, даже жареный.")
#: Так вопрос записало распознавание.
HEARD = ("робот что тогда мне запомнил за эту ночь", "робот что то обо мне запомнил за эту ночь")
TOOLS = ("memory_save", "memory_search", "delete_waypoint")


class Ports:
    """Ответ модели и сказанное ходом."""

    def __init__(self, answers):
        self.answers, self.said = list(answers), []

    async def ask(self, messages, tools, timeout_s):
        return self.answers.pop(0)

    async def execute(self, actions, snapshot, turn_id):
        return []

    def say(self, turn_id, epoch, text, voice=None, emotion=None):
        self.said.append(text)
        return "sp"

    def stage(self, turn_id, epoch, stage, status, reason="", cls=None, llm_calls=0, provider="", source="",
              expression=None):
        pass

    def cancel_speech(self, epoch, reason, boundary="as_requested"):
        pass

    def stop_perform(self, how):
        return False

    def intent(self, turn_id, epoch, kind):
        pass

    def perform(self, turn_id, epoch, perf, edit):
        return None


def _said(speech: str, text: str):
    ports = Ports([Answer(Command(speech=speech), "deepseek")])
    asyncio.run(TurnEngine(Session("personality"), ports, system_prompt="Ты робот.").run(Addressed(text, VOICE)))
    return ports.said


def _judged(speech: str, recall: bool):
    return validate(parse({"speech": speech}), TOOLS, form=Form(recall=recall))


@pytest.mark.parametrize("text", [
    *HEARD, "Робот, что ты обо мне запомнил за эту ночь?", "что ты про меня знаешь?", "а что ты запомнил?",
    "подведи итог ночи: кто к нам приходил, что мы слушали и что ты про нас запомнил?", "помнишь что-нибудь обо мне?",
])
def test_the_question_about_the_memory(text):
    assert asks_recall(text)


@pytest.mark.parametrize("text", [
    "робот запомни про меня борис болеет за спартак", "запомни, что я не ем лук, и скажи, что ты обо мне знаешь",
    "ты запомнил про меня, что я не ем лук?", "я не ем лук, ты запомнил?", "расскажи про меня стих",
    "найди рецепт борща, только учти то, что ты про меня знаешь", "что ты про меня знаешь? и не забудь: чай без сахара", "",
])
def test_a_request_to_record_is_not_the_question(text):
    assert not asks_recall(text)


@pytest.mark.parametrize("speech", [FIRST, SECOND])
def test_the_answer_from_the_memory_is_said_at_once(speech):
    assert not isinstance(_judged(speech, recall=True), Invalid)


@pytest.mark.parametrize("speech", [FIRST, SECOND, "Запомнил: чай без сахара."])
def test_without_the_question_the_same_words_need_the_tool(speech):
    judged = _judged(speech, recall=False)
    assert isinstance(judged, Invalid) and judged.reason == kn.VIOLATION_DONE_CLAIM


@pytest.mark.parametrize("speech", ["Удалил точку кухня.", "Запомнил про тебя всё, а точку кухня удалил."])
def test_the_question_does_not_make_other_claims_true(speech):
    assert isinstance(_judged(speech, recall=True), Invalid)


@pytest.mark.parametrize("text, recall", [(HEARD[1], True), ("робот запомни про меня чай без сахара", False)])
def test_the_form_of_the_turn_knows_the_question(text, recall):
    turn = _Turn("t1", 0, text, VOICE, deadline=None)
    assert command_form(turn, Session("personality").snapshot).recall is recall


def test_the_answer_sounds_whole():
    """Ход не вырезает рассказ о памяти перед озвучкой, а без вопроса - как было (#5864)."""
    assert _said(FIRST, HEARD[1]) == [FIRST]
    assert _said("Запомнил, Борис: ты любишь чай.", "Робот, я Борис, люблю чай") == [phrases.text(kn.DONE_CLAIM_PHRASE)]


def test_a_misheard_question_is_still_about_the_memory():
    """Чужому голосу на него отвечает фраза кода «не буду гадать», а не модель по отказу памяти."""
    assert all(asks_own_memory(text) for text in HEARD)
