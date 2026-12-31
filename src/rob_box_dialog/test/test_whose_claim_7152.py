"""Глагол прошедшего времени бывает не о роботе: «темп точно ускорился», «рад, что ты доехал», «Дед Мороз приехал».

Чат Telegram 31.12.2026, 05:53Z (rob_box_project#7152): человек рассуждал об уходящем годе, модель ответила по делу, и в ответе было
«…но темп точно ускорился». Валидатор прочитал это как «говорю быстрее» без ``set_speed`` (``done_claim``), повтор вернулся с теми же
словами, и человек получил «Этого я не сделал — скажи ещё раз, что нужно». Подлежащее глагола ищет ``words._without_others``: о ком-то
другом робот не лжёт, а глагол без подлежащего - по-прежнему о нём.
"""

from __future__ import annotations

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Invalid, parse, validate
from rob_box_dialog.words import done_claims

TOOLS = ("set_speed", "delete_waypoint", "save_waypoint", "memory_save", "navigate_to_waypoint", "set_volume")
#: Конец ответа модели дословно.
LIVE = "Сингулярность, может, и не по расписанию, но темп точно ускорился."


def test_the_live_answer_is_said():
    assert done_claims(LIVE) == ()
    assert not isinstance(validate(parse({"speech": LIVE}), TOOLS), Invalid)


@pytest.mark.parametrize("text", [
    # назван человек
    "Рад, что ты доехал без приключений!", "Ты сел и доехал за час.", "Вижу, ты отметил точку на карте.",
    "Ты сам удалил старое, вот оно и пропало.", "Кто-то убавил звук, и стало тихо.", "Он приехал и сразу уснул.",
    # рассказ о нём продолжается через «а», «и»
    "Год назад ты только учился, а сегодня поехал и записал ролик.",
    # назван кто-то третий, до глагола и после него
    "Дед Мороз приехал, встречайте!", "Приехал Дед Мороз!", "Папа поехал за ёлкой.", "Дед Мороз сел и поехал к вам.",
    "Год пролетел, мир ускорился.", "Интернет сегодня замедлился, подождём.", "Интернет стал быстрее.", "И поехал он в лес.",
    # похвала: человек не назван, но речь о нём
    "Рад, что доехал. Отдыхай!", "Хорошо, что доехал.", "Спасибо, что записал ролик про машину.",
    # вопрос человеку
    "Как доехал?", "С приездом! Ну что, доехал?",
])
def test_the_verb_of_somebody_else_is_not_a_claim(text):
    assert done_claims(text) == ()


@pytest.mark.parametrize("text, kind", [
    ("Ускорился!", "speed"), ("Хорошо, ускорился.", "speed"), ("Готово, чуть замедлился.", "speed"), ("Голос стал быстрее.", "speed"),
    ("Стал говорить помедленнее.", "speed"), ("Приехал.", "motion"), ("Готово, доехал до деканата.", "motion"),
    ("Наконец доехал до кухни.", "motion"), ("До кухни доехал.", "motion"), ("Приехал вовремя.", "motion"),
    ("Поехал искать кота.", "motion"), ("Развернулся и поехал в зал.", "motion"), ("Робот приехал на кухню.", "motion"),
    ("Ты просил, и я приехал.", "motion"), ("Рад, что я доехал.", "motion"), ("Приехал на точку холл. Как доехал ты?", "motion"),
    ("Файл удалил.", kn.ERASED_CLAIM), ("Как ты просил, удалил точку склад.", kn.ERASED_CLAIM),
    ("Как ты просил, и удалил точку склад.", kn.ERASED_CLAIM), ("Готово, удалил точку — что дальше?", kn.ERASED_CLAIM),
    ("Точка удалена.", kn.ERASED_CLAIM),
])
def test_the_verb_of_the_robot_is_still_a_claim(text, kind):
    assert done_claims(text) == (kind,)


def test_the_lie_beside_a_story_is_caught():
    judged = validate(parse({"speech": "Дед Мороз приехал, а точку склад я удалил."}), TOOLS)
    assert isinstance(judged, Invalid) and judged.reason == kn.VIOLATION_DONE_CLAIM
    assert set(judged.all[0].allowed) == set(kn.DONE_CLAIMS[kn.ERASED_CLAIM].tools)
