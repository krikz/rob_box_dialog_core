"""Марафон 29.12.2026: красные шаги, где робот отвечал, не прочитав, или обещал, не сделав (rob_box_project, 126 из 133).

* n105 («доложи статус: всё ли у тебя работает, ничего не отвалилось?»): «системы работают, ничего не отвалилось» - без
  ``get_robot_status``. Состояние читает код, до модели (``status_ask``, ``turn.catalog_to_read``).
* n401 («какими голосами ты умеешь говорить?»): список по памяти, повтор, молчание провайдера 10 с - верный ответ через 24 с.
  Каталог тоже читает код: модель отвечает по нему первым же вызовом.
* n405 («а теперь переключись на голос Джейн»): из-за «теперь» фраза ушла модели, и та дважды пообещала голос без тула.
* n506 («Ускоряю, но не сильно»): музыка играла, как играла. Обещание темпа без тула - нарушение, как голос и тон (#4020).
* n707 («расскажи про песню про енота: кто, про что, сколько длится»): библиотеку модель смотрела двумя минутами раньше и
  пересказала ту выдачу - «42 и 53 секунды, рок»; песня, что появилась после, длится 39 секунд и в чиптюне.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases, status_ask, track_ref
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Command, Invalid, ToolCall, parse, unkept_voice_promises, validate
from rob_box_dialog.grammar import Tier1Command, match
from rob_box_dialog.session import Session, SessionSnapshot
from rob_box_dialog.turn import TurnEngine
from rob_box_dialog.words import voice_promises
from rob_box_dialog_host import tts_voice_registry as registry

from test_sound_answer_after_query_n109 import Ports, _answer

HEALTHY = {"systems": {"system_health_status": "HEALTHY", "failed_nodes": [], "missing_nodes": []}, "battery_level": 87.0}


def _engine(ports):
    return TurnEngine(Session("personality"), ports, system_prompt="Ты робот.")


def _hear(engine, text):
    return asyncio.run(engine.run(Addressed(text, VOICE)))


# --- n105: состояние робота -------------------------------------------------------------------------------------------

N105 = "робот доложи статус все ли у тебя работает ничего не отвалилось"


@pytest.mark.parametrize("text", [
    N105, "Робот, доложи статус", "какой у тебя статус", "у тебя всё работает?", "ничего не отвалилось?", "ты исправен?",
    "как ты себя чувствуешь?", "проверь свои системы", "Робот, всё работает?",
])
def test_a_question_about_the_robot_itself(text):
    assert status_ask.asked(text), text


@pytest.mark.parametrize("text", [
    "как дела", "какой статус у заказа", "у меня всё сломалось", "все на месте", "расскажи про здоровье",
    "у меня машина не работает", "",
])
def test_not_about_the_robot(text):
    assert not status_ask.asked(text), text


def test_n105_the_code_reads_the_status_and_the_model_answers_by_it():
    ports = Ports([_answer(speech="Всё работает, заряда 87 процентов.")], {kn.STATUS_TOOL: ("done", HEALTHY)})
    _hear(_engine(ports), N105)
    assert ports.executed == [[(kn.STATUS_TOOL, {})]], "тул прочитал код, один раз"
    assert len(ports.asked) == 1 and "HEALTHY" in str(ports.asked[0]), "данные - в первом же запросе"
    assert ports.said == ["Всё работает, заряда 87 процентов."]


def test_the_model_asks_for_what_the_code_has_just_read():
    """Она вправе начать с того же вызова: ей возвращают прочитанное, второй раз тул не зовут."""
    ports = Ports([_answer(actions=(ToolCall(kn.STATUS_TOOL),)), _answer(speech="Всё работает.")],
                  {kn.STATUS_TOOL: ("done", HEALTHY)})
    _hear(_engine(ports), N105)
    assert ports.executed == [[(kn.STATUS_TOOL, {})]] and len(ports.asked) == 2
    assert ports.said == ["Всё работает."]


def test_small_talk_reads_nothing():
    ports = Ports([_answer(speech="Отлично, а у тебя?")])
    _hear(_engine(ports), "робот как дела")
    assert ports.executed == [] and ports.said == ["Отлично, а у тебя?"]


# --- n401: каталог голосов --------------------------------------------------------------------------------------------


def test_n401_the_code_reads_the_voices_before_the_model():
    voices = {"providers": [{"provider": "yandex", "label": "Яндекс", "voices_count": 13}]}
    ports = Ports([_answer(speech="У Яндекса тринадцать голосов.")], {kn.VOICE_CATALOG_TOOL: ("done", voices)})
    _hear(_engine(ports), "робот какими голосами ты умеешь говорить перечисли что у тебя есть")
    assert ports.executed == [[(kn.VOICE_CATALOG_TOOL, {})]]
    assert len(ports.asked) == 1 and "Яндекс" in str(ports.asked[0])
    assert ports.said == ["У Яндекса тринадцать голосов."]


def test_n401_a_list_that_does_not_fit_is_said_as_a_summary():
    """Модель и по данным перечисляет всех подряд, и мост обрывает её на «и так далее»: звучит сводка по тем же данным."""
    voices = {"providers": [{"provider": "yandex", "label": "Яндекс", "voices_count": 13},
                            {"provider": "minimax", "label": "MiniMax", "voices_count": 40}]}
    cut = f"Я говорю голосами Алёна, Джейн, Захар {phrases.text(kn.SPEECH_CUT_PHRASE)}"
    ports = Ports([_answer(speech=cut)], {kn.VOICE_CATALOG_TOOL: ("done", voices)})
    _hear(_engine(ports), "робот какими голосами ты умеешь говорить перечисли что у тебя есть")
    said, = ports.said
    assert "Яндекс — 13" in said and "MiniMax — 40" in said and "Алёна" not in said


def test_a_cut_answer_about_something_else_stays():
    """У ответа не о каталоге сводки нет: звучит то, что успело."""
    cut = f"Первое, второе, третье {phrases.text(kn.SPEECH_CUT_PHRASE)}"
    ports = Ports([_answer(speech=cut)])
    _hear(_engine(ports), "робот расскажи подробно как ты говоришь с людьми")
    assert ports.said == [cut]


# --- n405: смена голоса словами ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "а теперь переключись на голос джейн", "Робот, а теперь переключись на голос Джейн", "тогда говори голосом джейн",
    "ладно, давай голос джейн", "лучше голосом джейн",
])
def test_n405_linking_words_do_not_hide_the_voice(text):
    idle = SessionSnapshot(agent="personality", session_id="t", epoch=0, started_at=0.0)
    voices = registry.named_voices_for("yandex") + registry.named_voices_elsewhere("yandex")
    assert match(text, idle, voices) == Tier1Command("set_voice", {"voice": "jane"}), text


# --- n506: «ускоряю» без тула -----------------------------------------------------------------------------------------

N506 = "Ускоряю, но не сильно."
TOOLS = ("edit_music", "set_speed", "stop_music", "play_animation")


@pytest.mark.parametrize("speech", [N506, "Сейчас ускорю.", "Замедляю бит.", "Хорошо, замедлю."])
def test_n506_a_promised_tempo_needs_a_tool(speech):
    assert voice_promises(speech) == ("tempo",)
    judged = validate(parse({"speech": speech}), TOOLS)
    assert isinstance(judged, Invalid) and judged.reason == kn.VIOLATION_VOICE_PROMISE


@pytest.mark.parametrize("tool, args", [("edit_music", {"action": "tempo_up"}), ("set_speed", {"action": "faster"})])
def test_the_tempo_of_the_music_or_of_the_speech_keeps_it(tool, args):
    assert unkept_voice_promises(Command(speech=N506, actions=(ToolCall(tool, args),))) == ()


@pytest.mark.parametrize("speech", ["Не ускоряю.", "Быстрее не могу, это предел.", "Темп прежний."])
def test_no_promise_of_a_tempo(speech):
    assert voice_promises(speech) == ()


# --- n707: песня, о которой спросили ----------------------------------------------------------------------------------

ORDER = "Робот, сгенерируй песню своим голосом про енота-механика."
N707 = "робот расскажи про песню про енота кто про что сколько длится"
CARD = {"track": {"title": "Енот-механик", "genre": "chiptune", "duration_ms": 39000}}
TOPIC = ("енот", "механик")


def test_n707_the_code_reads_the_card_of_the_ordered_song():
    order = ToolCall(kn.GENERATE_TOOL, {"kind": "song", "theme": "енот-механик"})
    ports = Ports([_answer(actions=(order,)), _answer(speech="«Енот-механик», чиптюн, тридцать девять секунд.")],
                  {kn.LIBRARY_TOOL: ("done", CARD)})
    engine = _engine(ports)
    _hear(engine, ORDER)
    asked = len(ports.asked)
    _hear(engine, N707)
    assert ports.executed[-1] == [(kn.LIBRARY_TOOL, {"action": "info", track_ref.REF_ARG: track_ref.LAST_GENERATED})]
    assert len(ports.asked) == asked + 1 and "chiptune" in str(ports.asked[-1]), "карточка - в первом же запросе"
    assert ports.said[-1] == "«Енот-механик», чиптюн, тридцать девять секунд."


@pytest.mark.parametrize("text, expected", [
    (N707, True), ("что за песня про енота", True), ("о чём песня про механика", True),
    ("сколько длится песня про енота", True), ("кто поёт песню про енота", True),
    ("включи песню про енота", False), ("удали песню про енота", False), ("расскажи и поставь песню про енота", False),
    ("расскажи про вчерашнюю песню про енота", False), ("расскажи про песню про кота", False),
    ("расскажи про енота", False), ("расскажи про эту песню", False),  # «эта» бывает и играющей
])
def test_who_asks_about_the_ordered_song(text, expected):
    assert track_ref.asks_about_generated(text, TOPIC) is expected, text


def test_nothing_was_ordered():
    assert not track_ref.asks_about_generated(N707, ())
