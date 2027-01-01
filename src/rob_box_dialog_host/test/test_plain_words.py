"""Мост команд: одни слова вместо вызова ``command`` — это речь модели, а не повод просить команду заново.

28.12.2026 робот и колонка перешли на DeepSeek из подписки MiniMax. ``tool_choice="required"`` сервер там не исполняет:
из десяти обычных вопросов на четыре пришла готовая реплика без вызова. Повтор стоил полторы секунды, а на нём модель
хваталась за тул: колонку спросили «что тут происходило без меня», она верно ответила словами — и вместо них взялась
перерисовывать картинку на лампе. Фейковый провайдер стоит за НАСТОЯЩИМ мостом.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Command, Form, Invalid, turn_form
from rob_box_dialog_host import command_bridge
from rob_box_dialog_host.command_bridge import CommandModeLLM, said_plainly
from rob_box_llm.provider import LLMMessage, LLMResponse, ProviderCapabilities, ToolCall
from rob_box_llm.providers.fake import FakeLLMProvider

TOOLS = ("search_web", "get_current_time", "play_animation", "memory_save")
#: Ответы модели дословно, 28.12.2026.
KNIGHT = "Пока вас не было, я нарисовал на лампе кота-печеньку. Больше ничего существенного не происходило."
OFFER = "«Кек» — принимаю как знак удовлетворения. Если ролик не тот, что вы имели в виду, скажите, и я поищу иначе."
ADDRESSED = Form(passed=False)


def _ask(*replies, form=ADDRESSED, mode=None):
    """Запрос хода через мост: модель отвечает по порядку. Команда хода, строки лога и сколько раз её спросили."""
    log, left = [], list(replies)

    async def model(msgs, schemas, settings) -> LLMResponse:
        reply = left.pop(0)
        if isinstance(reply, LLMResponse):
            return reply
        return LLMResponse(content=reply, finish_reason="stop")

    inner = FakeLLMProvider(on_complete=model, name="deepseek",
                            capabilities=mode or ProviderCapabilities(tools=True, tool_choice=True))
    messages = [LLMMessage(role="system", content="Ты колонка."), LLMMessage(role="user", content="что было без меня")]
    with turn_form(form):
        response = asyncio.run(CommandModeLLM(inner, log=log.append).complete(
            messages, tools=command_bridge._schemas(TOOLS)))
    return response.command, log, len(replies) - len(left)


def _calls(name, args, content=""):
    return LLMResponse(content=content, tool_calls=(ToolCall("c1", name, args),), finish_reason="tool_calls")


@pytest.mark.parametrize("words", [KNIGHT, OFFER, "Сто два.", "  Хорошо.\n"])
def test_words_without_a_call_are_the_speech(words):
    command, log, asked = _ask(words)
    assert asked == 1 and isinstance(command, Command) and command.speech == words.strip() and not command.actions
    assert any("verdict=speech" in line for line in log)


@pytest.mark.parametrize("mode", [
    ProviderCapabilities(tools=True), ProviderCapabilities(json_mode=True), ProviderCapabilities()])
def test_in_every_mode(mode):
    command, _log, asked = _ask(KNIGHT, mode=mode)
    assert asked == 1 and command.speech == KNIGHT


def test_json_in_the_text_is_the_command_itself():
    command, _log, asked = _ask('{"speech": "Сто два."}')
    assert asked == 1 and command.speech == "Сто два."


@pytest.mark.parametrize("content", [
    "<command>\n<speech>Скибиди-дубиди-ду!</speech>\n</command>", "<speech>Скибиди-дубиди-ду!</speech>"])
def test_a_command_printed_in_tags_is_its_words(content):
    """Колонка, 01.01.2027: модель напечатала команду тегами, и теги ушли бы в динамик."""
    command, _log, asked = _ask(content)
    assert asked == 1 and command.speech == "Скибиди-дубиди-ду!"


def test_words_next_to_a_tool_give_way_to_it():
    """Слова рядом с вызовом — «сейчас поищу»: действие важнее, а о нём скажет код."""
    command, _log, asked = _ask(_calls("search_web", {"query": "почему снег скрипит"}, content="Сейчас узнаю."))
    assert asked == 1 and [action.tool for action in command.actions] == ["search_web"] and not command.speech


def test_a_promise_in_plain_words_is_still_judged():
    """«Включу музыку» без тула — ложь и словами: повтор, как и в поле ``speech``."""
    command, log, asked = _ask("Включу музыку.", _calls(kn.COMMAND_TOOL, {"speech": "Музыки у меня нет."}))
    assert asked == 2 and command.speech == "Музыки у меня нет."
    assert any(kn.VIOLATION_MUSIC_PROMISE in line for line in log)


@pytest.mark.parametrize("content", [
    '{"speech": "Сто', "", "   ", "<command><speech>Сто дв", '<invoke name="memory_save"><parameter name="fact">любит чай</parameter></invoke>'])
def test_a_scrap_is_not_speech(content):
    command, _log, asked = _ask(content, _calls(kn.COMMAND_TOOL, {"speech": "Слушаю."}))
    assert asked == 2 and command.speech == "Слушаю."


def test_where_silence_is_an_answer_words_are_asked_again():
    """Подхват чужого разговора: «никто не обращается, промолчу» — мысль, а не реплика."""
    thought = "Это они между собой, отвечать не буду."
    command, _log, asked = _ask(thought, _calls(kn.COMMAND_TOOL, {"passed": "not_addressed"}), form=Form(passed=True))
    assert asked == 2 and command.passed == "not_addressed"
    assert not said_plainly(thought)  # вне хода форма открыта: решать нечем, повтор


def test_words_twice_where_silence_is_an_answer_stay_unsaid():
    command, _log, asked = _ask("Промолчу.", "Промолчу.", form=Form(passed=True))
    assert asked == 2 and isinstance(command, Invalid) and command.reason == "no_command"
