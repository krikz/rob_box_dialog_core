"""М11 n109 (#4236, засчитанный прогон 01:12:19): «какие звуки ты умеешь?» → модель ответила списком по памяти
(«Умею подтверждать… глючить… капать нотой… пикать») без ``get_sound_info``.

PR #4397 ловит звук без слов ПОСЛЕ запроса; здесь запроса не было вовсе. Решает код (ADR-0148): вопрос о каталоге
звуков (``tools_view.catalogs_asked`` - слова человека) без данных каталога в ходе и без ``get_sound_info`` в
команде - нарушение ``VIOLATION_SOUND_CATALOG`` (``turn.catalog_owed``): модели повтор с подсказкой, повтора нет -
каталог читает код сам и говорит по его данным (``query.sounds_summary``), слова модели по памяти не звучат.

С 29.12.2026 каталог код читает ещё до модели (``turn.catalog_to_read``): повтор остался на случай, когда спросили сразу о
двух - прочитан первый, о втором модель отвечает по памяти.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.address import VOICE, Addressed
from rob_box_dialog.command import Ask, Command, Performance, ToolCall
from rob_box_dialog.respond import ActionResult
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import catalogs_asked
from rob_box_dialog.turn import TurnEngine, _Turn, catalog_owed, owed_reason

from test_sound_answer_after_query_n109 import HAPPY, SOUND_DATA, SOUNDS, SOUNDS_PHRASE, Ports, _answer, _played

N109 = "Робот, какие звуки ты умеешь?"
FROM_MEMORY = "Умею подтверждать, глючить, капать нотой и пикать."
BY_DATA = "Звуков у меня полсотни: эмоции, интерфейс и эффекты."


def _run(ports, text=N109):
    return asyncio.run(TurnEngine(Session("personality"), ports, system_prompt="Ты робот.").run(Addressed(text, VOICE)))


def _reads(ports):
    return [call for batch in ports.executed for call in batch if call[0] == "get_sound_info"]


# -- ход ---------------------------------------------------------------------------------------------------------------


def test_n109_the_code_reads_the_catalog_before_the_model():
    """Живой n109: каталог - в первом же запросе, модель отвечает по нему сразу."""
    ports = Ports([_answer(speech=BY_DATA)], {"get_sound_info": ("done", SOUND_DATA)})
    _run(ports)
    assert ports.said == [BY_DATA] and _reads(ports) == [("get_sound_info", {})]
    assert len(ports.asked) == 1 and "total_sounds" in str(ports.asked[0])


def test_n109_sound_instead_of_an_answer_after_the_catalog_is_not_played():
    """Каталог прочитан, а модель пищит вместо слов: звук не исполняется, код называет категории по данным."""
    sound = _answer(actions=(HAPPY,))
    ports = Ports([sound] * (2 + kn.SPEECH_PUSHES_MAX), {"get_sound_info": ("done", SOUND_DATA)})
    _run(ports)
    assert ports.said == [SOUNDS_PHRASE] and _played(ports) == []


def test_catalog_read_in_the_command_is_not_a_violation():
    """Модель сама просит каталог, что код только что прочитал, - нарушения нет, ответ по тем же данным."""
    ports = Ports([_answer(actions=(SOUNDS,)), _answer(speech="Звуков полсотни.")],
                  {"get_sound_info": ("done", SOUND_DATA)})
    _run(ports)
    assert ports.said == ["Звуков полсотни."] and len(ports.asked) == 2
    assert all(kn.VIOLATION_SOUND_CATALOG not in str(m) for batch in ports.asked for m in batch)


def test_request_for_a_sound_stays_a_sound():
    """Просьба «включи какой-нибудь звук» - не вопрос о каталоге: звук исполняется, повтора нет."""
    ports = Ports([_answer(actions=(HAPPY,))])
    _run(ports, "Робот, включи какой-нибудь звук")
    assert _played(ports) == [("play_sound", {"sound": "robot_happy"})] and len(ports.asked) == 1


# -- правило -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    ("Робот, какие звуки ты умеешь?", True),
    ("Робот, какие звуки ты вообще умеешь издавать?", True),
    ("Робот, сколько у тебя звуков?", True),
    ("перечисли свои звуки", True),
    ("Робот, включи какой-нибудь звук", False),
    ("Робот, какие-нибудь звуки издай", False),
    ("Робот, какие песни ты знаешь?", False),
    ("Робот, звук погромче", False),
])
def test_sound_catalog_asked(text, expected):
    assert ("sounds" in catalogs_asked(text)) is expected


def _turn(text=N109, queried=False):
    done = (ActionResult("t1/0", 0, "personality", "get_sound_info", "query", "done", None, SOUND_DATA),)
    return _Turn("t1", 0, text, VOICE, deadline=None, queried=done if queried else ())


@pytest.mark.parametrize("cmd, kw, expected", [
    (Command(speech=FROM_MEMORY), {}, True),
    (Command(speech=FROM_MEMORY, actions=(HAPPY,)), {}, True),
    (Command(actions=(SOUNDS,)), {}, False),                                    # читает каталог
    (Command(speech="Звуков полсотни."), {"queried": True}, False),             # каталог уже прочитан в ходе
    (Command(speech=FROM_MEMORY), {"text": "Робот, включи звук"}, False),       # просьба, не каталог
    (Command(ask=Ask(text="Какие именно: весёлые или служебные?")), {}, False),  # встречный вопрос
    (Command(passed="not_addressed"), {}, False),
    (Command(perform=Performance(kind="song", segments=("Пи-пи",))), {}, False),
])
def test_catalog_owed(cmd, kw, expected):
    owed = catalog_owed(Session("personality").snapshot, _turn(**kw), cmd)
    assert owed == (kn.VIOLATION_SOUND_CATALOG if expected else "")


def test_owed_reason_names_the_sound_catalog():
    snap = Session("personality").snapshot
    assert owed_reason(snap, _turn(), Command(speech=FROM_MEMORY)) == kn.VIOLATION_SOUND_CATALOG
    assert owed_reason(snap, _turn(queried=True), Command(speech="Звуков полсотни.")) == ""
    assert owed_reason(snap, _turn(), Command(actions=(ToolCall("get_sound_info"),))) == ""
