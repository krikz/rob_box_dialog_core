"""Слова модели рядом с тулами, об исходе которых говорит код, отбрасываются, второго вызова модели нет.

Журнал робота 26–28.12.2026 (Loki, ``voice-assistant``): 16 первых ответов модели отбиты ``speech_with_actions``.
По 14 из них мост позвал модель второй раз, и все 14 повторов вернули тот же тул без слов: ``stop_music`` 5 раз
(с теми же аргументами), ``later`` 4, ``dj_set`` 3, ``request_music`` 1. Повтор стоил медианы 1,6 с, до 3,6 с,
и ~15 тыс. токенов; на «выключи музыку» всё это время играла музыка. Слова модели всё равно не звучали:
«Выключил музыку.», фразу старта сета, ожидание сочинения и «Завтра в семь утра разбужу вас.» говорит код
(``knowledge.SPOKEN_OUTCOME_TOOLS``, ``command._drop_speech_beside_spoken``).
"""

from types import SimpleNamespace

import pytest

from rob_box_core.tool_catalog import TOOL_CATALOG
from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Command, Invalid, parse, validate

ALL = [t.name for t in TOOL_CATALOG]

#: Первые ответы модели в журнале робота (``verdict=invalid:speech_with_actions``), слова — как были.
LIVE_STOP_ENOUGH = '{"speech": "Хорошо, на сегодня всё.", "actions": [{"tool": "stop_music", "args": {}}]}'
LIVE_STOP_GOOD_EVENING = ('{"speech": "Выключаю. До завтра, хорошего вечера!", '
                          '"actions": [{"tool": "stop_music", "args": {"boundary": "now"}}]}')
LIVE_CLUB_SET = ('{"speech": "Ставлю клубный сет на четыре трека.", "actions": [{"tool": "dj_set", "args": '
                 '{"action": "start", "theme": "клубный сет на синтезаторе", "style": "club", "tracks": 4}}]}')
LIVE_CALM_TRACK = ('{"speech": "Ставлю спокойную мелодию.", "actions": [{"tool": "request_music", "args": '
                   '{"intent": "track", "text": "включи спокойную музыку", "mood": "calm", "genre": "auto"}}]}')
LIVE_ALARM = ('{"speech": "Хорошо, разбужу вас в семь утра.", "actions": [{"tool": "later", "args": '
              '{"do": "act", "when": "в семь утра", "what": "разбуди меня", "promise": "разбужу вас в семь утра"}}]}')

#: Робот, набор №45, 29.12.2026 05:14Z: «робот, выключайся» - модель спросила сама, хотя вопрос задаёт код.
LIVE_POWER_OFF = '{"speech": "Выключиться совсем?", "actions": [{"tool": "power_off", "args": {}}]}'

LIVE_ANSWERS = {
    "power_off": LIVE_POWER_OFF,
    "stop_music": LIVE_STOP_ENOUGH,
    "stop_music boundary": LIVE_STOP_GOOD_EVENING,
    "dj_set start": LIVE_CLUB_SET,
    "request_music": LIVE_CALM_TRACK,
    "later": LIVE_ALARM,
}


def _valid(raw, session=None):
    checked = validate(parse(raw), ALL, session)
    assert isinstance(checked, Command), checked
    return checked


def _violations(raw, session=None):
    checked = validate(parse(raw), ALL, session)
    assert isinstance(checked, Invalid), checked
    return {v.reason for v in checked.violations}


@pytest.mark.parametrize("name", sorted(LIVE_ANSWERS))
def test_live_answer_runs_without_words_and_without_a_second_call(name):
    raw = LIVE_ANSWERS[name]
    asked = parse(raw)
    checked = _valid(raw)
    assert checked.speech is None and "speech" in checked.dropped
    assert [a.tool for a in checked.actions] == [a.tool for a in asked.actions]
    assert [dict(a.args) for a in checked.actions] == [dict(a.args) for a in asked.actions]


def test_every_listed_tool_has_its_own_words_in_code():
    """Код говорит об исходе каждого тула таблицы — иначе отброшенные слова оставили бы ход немым."""
    for tool in kn.SPOKEN_OUTCOME_TOOLS:
        assert tool in kn.TOOL_PHRASES, tool


def test_a_stop_without_words_is_untouched():
    checked = _valid('{"actions": [{"tool": "stop_music", "args": {}}]}')
    assert checked.speech is None and "speech" not in checked.dropped


def test_words_that_promise_more_music_than_the_command_plays_are_judged_as_before():
    """«Выключаю и ставлю джаз» с одним стопом — команде не хватает тула, повтор даёт модели его добавить."""
    raw = '{"speech": "Выключаю музыку и включу джаз.", "actions": [{"tool": "stop_music", "args": {}}]}'
    reasons = _violations(raw)
    assert kn.VIOLATION_SPEECH_WITH_ACTIONS in reasons


def test_words_that_claim_a_trip_beside_a_music_stop_are_judged_as_before():
    raw = '{"speech": "Выключаю музыку, сейчас поеду на кухню.", "actions": [{"tool": "stop_music", "args": {}}]}'
    reasons = _violations(raw)
    assert kn.VIOLATION_SPEECH_WITH_ACTIONS in reasons


def test_a_question_beside_a_music_stop_is_judged_as_before():
    """Вопрос ждёт ответа — его не отбрасываем молча."""
    reasons = _violations('{"speech": "Выключить совсем или потише?", "actions": [{"tool": "stop_music", "args": {}}]}')
    assert kn.VIOLATION_SPEECH_WITH_ACTIONS in reasons


def test_a_question_beside_power_off_and_another_tool_is_judged_as_before():
    """Вопрос задаёт код только у ``power_off``; рядом стоп музыки - вопрос модели судится, как раньше."""
    raw = ('{"speech": "Выключиться совсем?", "actions": [{"tool": "power_off", "args": {}}, '
           '{"tool": "stop_music", "args": {}}]}')
    assert kn.VIOLATION_SPEECH_WITH_ACTIONS in _violations(raw)


def test_words_beside_a_listed_tool_and_another_loud_action_are_judged_as_before():
    """Рядом с музыкой есть поездка — правило не трогает речь, её судит ``speech_with_actions``."""
    raw = ('{"speech": "Выключаю музыку и останавливаюсь.", "actions": [{"tool": "stop_music", "args": {}}, '
           '{"tool": "stop_navigation"}]}')
    assert kn.VIOLATION_SPEECH_WITH_ACTIONS in _violations(raw)


def test_the_text_channel_keeps_its_words_beside_music():
    """У телеграм-агента речь рядом с действиями — текст в чат, он законен и не отбрасывается."""
    checked = _valid(LIVE_STOP_ENOUGH, session=SimpleNamespace(agent=kn.TEXT_CHANNEL_AGENT))
    assert checked.speech == "Хорошо, на сегодня всё." and "speech" not in checked.dropped
