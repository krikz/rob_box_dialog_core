"""Тул ``command`` без принуждения: напоминание стоит в самом конце запроса (замер 28.12.2026, 0.7.354).

Сервер MiniMax ``tool_choice`` не исполняет, и DeepSeek-Flash, и MiniMax-M3 отвечали голым текстом в половине реплик
робота: ход переспрашивал, человек ждал лишние полторы секунды.
"""

import asyncio

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.degrade import select_mode
from rob_box_dialog_host.command_bridge import CommandModeLLM, query_done
from rob_box_llm.provider import ImagePart, LLMMessage, LLMResponse, ProviderCapabilities, ToolCall, ToolResult
from rob_box_llm.providers.fake import FakeLLMProvider

OFFERED = ProviderCapabilities(tools=True)
FORCED = ProviderCapabilities(tools=True, tool_choice=True)
SYSTEM = LLMMessage(role="system", content="Ты робот.")
ASKED = LLMMessage(role="user", content="сколько заряда?")


def _sent(messages, capabilities=OFFERED, replies=({"speech": "Восемьдесят семь процентов."},)):
    """Что ушло модели: по списку сообщений на каждый запрос хода. Ответ-строка — голый текст без вызова тула."""
    sent, left = [], list(replies)

    async def model(msgs, schemas, settings) -> LLMResponse:
        sent.append((list(msgs), settings))
        reply = left.pop(0)
        if isinstance(reply, str):
            return LLMResponse(content=reply, finish_reason="stop")
        return LLMResponse(content="", tool_calls=(ToolCall("c1", kn.COMMAND_TOOL, reply),), finish_reason="tool_calls")

    bridge = CommandModeLLM(FakeLLMProvider(on_complete=model, name="deepseek", capabilities=capabilities))
    response = asyncio.run(bridge.complete(messages))
    return sent, response.command


def test_the_reminder_ends_the_last_reply_of_the_person():
    ((messages, settings),), command = _sent([SYSTEM, ASKED])
    assert select_mode(OFFERED) == "tool_offered" and settings.tool_choice is None
    assert [message.role for message in messages] == ["system", "user"]
    assert messages[-1].content.startswith(ASKED.content + "\n<reply_format>")
    assert messages[-1].content.endswith("</reply_format>") and "command" in messages[-1].content
    assert command.speech == "Восемьдесят семь процентов."


def test_the_reminder_ends_the_data_the_tool_returned():
    """Адаптер шлёт модели ``tool_result``, а ход узнаёт данные запроса по началу ``content``: дописаны оба."""
    data = '{"' + kn.QUERY_RESULTS_FIELD + '": []}'
    call = LLMMessage(role="assistant", content="", tool_calls=(ToolCall("c0", kn.COMMAND_TOOL, {}),))
    answer = LLMMessage(role="tool", content=data, tool_call_id="c0", tool_result=ToolResult("c0", data))
    ((messages, _settings),), _command = _sent([SYSTEM, ASKED, call, answer])
    last = messages[-1]
    assert last.role == "tool" and last.tool_result.tool_call_id == "c0"
    assert last.content == last.tool_result.content and last.content.endswith("</reply_format>")
    assert query_done(messages)
    assert "reply_format" not in messages[1].content, "напоминание одно, в конце"


def test_a_server_that_enforces_the_tool_needs_no_reminder():
    ((messages, settings),), _command = _sent([SYSTEM, ASKED], FORCED)
    assert settings.tool_choice == "required" and messages[-1].content == ASKED.content


@pytest.mark.parametrize("last", [
    LLMMessage(role="assistant", content="Сейчас посмотрю."),
    LLMMessage(role="user", content=(ImagePart(source="https://robot.test/frame.jpg"),)),
])
def test_after_a_picture_or_the_models_own_words_the_reminder_is_a_separate_message(last):
    ((messages, _settings),), _command = _sent([SYSTEM, ASKED, last])
    assert messages[-2] == last
    assert messages[-1].role == "user" and messages[-1].content.startswith("<reply_format>")


def test_bare_words_are_still_asked_again():
    """Напоминание не принуждение: голый текст по-прежнему не звучит, а переспрашивается."""
    sent, command = _sent([SYSTEM, ASKED], replies=("Восемьдесят семь.", {"speech": "Восемьдесят семь процентов."}))
    assert len(sent) == 2 and command.speech == "Восемьдесят семь процентов."
