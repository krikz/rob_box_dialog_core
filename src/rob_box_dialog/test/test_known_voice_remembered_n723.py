"""Голос собеседника уже записан - «голос ваш я запомнил» ему правда, а не слова без тула (марафон 29.12.2026, n723).

Узнанная Тамара (0,918) спросила: «Робот, а скажи-ка, ты же меня по голосу запомнил, как меня зовут?». Распознавание
написало «скажи ка» без дефиса, вопрос узнавания код не узнал, ход ушёл модели. Она ответила верно, но ``done_claim`` дважды
вернул ответ как ложь, и Тамара услышала «Этого я не сделал — скажи ещё раз, что нужно.». Записать голос заново модель тоже
не могла: на это ``known_voice_register``. Тем же прогоном в 18:01Z вернули и рассказ Борису о нём самом.
"""

from __future__ import annotations

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, strip_wake_word
from rob_box_dialog.command import Form, Invalid, parse, unkept_done_claims, validate
from rob_box_dialog.session import Session, SpeakerRef
from rob_box_dialog.speaker_adapter import asks_recognized, voice_on_record
from rob_box_dialog.turn import _Turn, command_form
from rob_box_dialog.words import done_claims, speaker_voice_claims

TAMARA = SpeakerRef(person_ref="6d1f", name="Тамара", name_state="confirmed")
#: Ответы модели на n723 дословно: журнал робота 29.12.2026, 18:18:56Z и 18:18:58Z.
FIRST = "Да, Тамара, голос ваш я запомнил — теперь узнаю вас по нему."
SECOND = ("Голос этот я узнаю — вы Тамара. А что я запомнил, я вам сказать не могу: сейчас голос в запись не поставить, такого"
          " действия у меня нет.")
#: Рассказ Борису о нём самом: журнал робота 29.12.2026, 18:01:02Z.
TO_BORIS = "Ты Борис, друг Саши. Болеешь за Спартак с девяносто восьмого года. Голос твой я запомнил отдельно."
TOOLS = ("register_speaker", "memory_save", "memory_search")


def _judged(speech: str, known: bool = True):
    return validate(parse({"speech": speech}), TOOLS, form=Form(voice_known=known))


@pytest.mark.parametrize("heard", [
    "робот а скажи ка ты же меня по голосу запомнил как меня зовут",  # так записало распознавание
    "Робот, а скажи-ка, ты же меня по голосу запомнил, как меня зовут?", "робот скажи ка ты меня узнал",
])
def test_the_particle_without_a_hyphen_is_still_the_question(heard):
    assert asks_recognized(strip_wake_word(heard))


@pytest.mark.parametrize("speech", [
    FIRST, SECOND, TO_BORIS, "Тамара, я запомнил вас по голосу.", "Да, я запомнил ваш голос.", "Голос твой запомнил!",
    "Теперь буду узнавать вас по голосу.",
])
def test_the_truth_about_a_known_voice_is_said(speech):
    """Голос записан - правда о нём звучит с первого раза."""
    assert not isinstance(_judged(speech), Invalid)


@pytest.mark.parametrize("speech", [FIRST, TO_BORIS, "Теперь буду узнавать вас по голосу."])
def test_the_same_words_to_a_stranger_are_a_lie(speech):
    """Голос не записан, и тула записи в команде нет - обещание пустое, как и было (#4541)."""
    judged = _judged(speech, known=False)
    assert isinstance(judged, Invalid) and judged.reason == kn.VIOLATION_DONE_CLAIM


@pytest.mark.parametrize("speech", [
    "Голос Бориса я запомнил.", "Запомнил этот голос.", "Тамара, твой голос знаю, а голос Бориса сейчас запомнил.",
    "Буду узнавать Бориса по голосу.",
])
def test_the_voice_of_another_person_still_needs_the_tool(speech):
    assert speaker_voice_claims(speech) != kn.KNOWN_VOICE_CLAIMS
    judged = _judged(speech)
    assert isinstance(judged, Invalid) and judged.reason == kn.VIOLATION_DONE_CLAIM


@pytest.mark.parametrize("speech", ["Запомнил, Борис: ты болеешь за Спартак.", "Удалил точку кухня.", "Поехал на кухню!"])
def test_a_known_voice_does_not_make_other_claims_true(speech):
    assert isinstance(_judged(speech), Invalid)


@pytest.mark.parametrize("speech", [
    "А что я запомнил, сказать не могу.", "Вот что я запомнил: ты любишь чай.", "Точки, что я запомнил: зал и кухня.",
    "Расскажу, что записал.", "Что я запомнил?",
])
def test_what_is_in_the_memory_is_not_a_record_of_now(speech):
    assert done_claims(speech) == ()


@pytest.mark.parametrize("speech", [
    "Скажу, что запомнил твою просьбу.", "Всё, что ты сказал, я запомнил: чай без сахара.", "Чай так чай, так что запомнил!",
])
def test_a_record_told_with_that_is_still_a_record(speech):
    assert done_claims(speech) == ("remember_fact",)


@pytest.mark.parametrize("speaker, known", [
    (TAMARA, True), (None, False), (SpeakerRef(person_ref="6d1f", name="Тамара", name_state="tentative"), False),
    (SpeakerRef(person_ref="6d1f", name_state="unknown"), False), (SpeakerRef(name_state="contested"), False),
])
def test_the_form_of_the_turn_knows_whose_voice_is_on_record(speaker, known):
    session = Session("personality")
    if speaker is not None:
        session.set_speaker(speaker)
    turn = _Turn("t1", 0, "робот что ты обо мне знаешь", VOICE, deadline=None)
    assert voice_on_record(speaker) is known
    assert command_form(turn, session.snapshot).voice_known is known


def test_the_author_of_a_picked_up_phrase_decides_not_the_session():
    """Подхват: говорит не собеседник сессии, а автор фразы (``turn.turn_speaker``)."""
    session = Session("personality")
    session.set_speaker(TAMARA)
    stranger = _Turn("t1", 0, "ты меня запомнил", VOICE, deadline=None, speaker=SpeakerRef(name_state="unknown"))
    assert command_form(stranger, session.snapshot).voice_known is False


def test_the_claim_itself_is_still_seen():
    """Слова не стали невидимы: правдой их делает состояние, а не таблица."""
    assert done_claims(FIRST) == ("remember_person",)
    assert unkept_done_claims(parse({"speech": FIRST})) == ("remember_person",)
