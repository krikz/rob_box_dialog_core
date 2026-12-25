"""«Пришли мне файл этой песни» (rob_box_project#5542): действие ``send`` библиотеки музыки глазами диалога.

Запись в чат шлёт тул робота, а ход обязан видеть его в срезе, сказать об исходе своей фразой («Включаю музыку.» тут
ложь) и пометить «эту песню» ссылкой: какая играет, модель не знает.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog import phrases
from rob_box_dialog.command import ToolCall
from rob_box_dialog.respond import ActionResult, classed, phrase_from_result
from rob_box_dialog.session import Session
from rob_box_dialog.tools_view import available_tools
from rob_box_dialog.track_ref import LAST_GENERATED, REF_ARG, bind_last_generated
from rob_box_dialog_host import media_phrases

SEND = ToolCall(kn.LIBRARY_TOOL, {"action": "send"})


def _outcome(status, reason=None, **data):
    """Исход вызова, как его видит ход: класс тула от исполнителя, аргументы - в данных."""
    result = ActionResult("t1/0", 0, kn.TEXT_CHANNEL_AGENT, SEND.tool, kn.TOOL_CLASSES[SEND.tool], status, reason,
                          {**dict(SEND.args), **data})
    return classed(result, SEND.args)


@pytest.mark.parametrize("agent", ["personality", kn.TEXT_CHANNEL_AGENT])
@pytest.mark.parametrize("text", ["пришли мне файл этой песни", "скинь файл", "пришли мп3", "отправь этот трек"])
def test_the_library_is_in_the_slice(agent, text):
    """«Скинь файл» о песне не говорит: она только что звучала."""
    offered = {tool.name for tool in available_tools(Session(agent).snapshot, None, agent, text)}
    assert kn.LIBRARY_TOOL in offered


def test_the_sent_file_has_its_own_words():
    result = _outcome("done", title="Утро")
    assert result.cls == "action.local"
    assert phrase_from_result(result).text == "Отправляю «Утро» файлом." == media_phrases.library_send_text("Утро")


@pytest.mark.parametrize("reason, said", [
    ("no_chat", "Файл присылаю только в Телеграм — попроси меня там."),
    ("no_file", "Файла у этой музыки нет: её играет синтезатор, а не запись."),
    ("no_track", "Не знаю, о каком треке речь: ничего из библиотеки ещё не играло."),
    ("file_lost", "Прислать не могу: «Утро» — запись не сохранилась."),
    ("disk_on_fire", phrases.text("music.library_fail")),
])
def test_a_refusal_says_why(reason, said):
    assert phrase_from_result(_outcome("rejected", reason, title="Утро")).text == said
    if reason != "disk_on_fire":
        assert media_phrases.library_unsent_text(reason, "Утро") == said


@pytest.mark.parametrize("text, marked", [
    ("пришли мне файл этой песни", True), ("скинь последнюю песню файлом", True), ("пришли песню про кота", False),
])
def test_this_song_is_a_reference(text, marked):
    """Id песни выбирает тул - он знает, что играет."""
    [call] = bind_last_generated([SEND], text)
    assert (call.args.get(REF_ARG) == LAST_GENERATED) is marked
