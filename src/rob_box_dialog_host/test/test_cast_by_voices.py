"""Героев у сказки - не больше, чем голосов у звучащего движка (``knowledge.with_cast``; rob_box_project#4084).

Живой робот, 27.12.2026 07:14:14Z, голос Химеры: на «расскажи длинную сказку про енота» модель прислала трёх героев с
репликами, а свободных голосов два. Валидатор команду отверг (``bad_cast``), повтор стоил 2,6 с и фразы «Секунду,
думаю.». Предел модель должна видеть до ответа, а не узнавать из отказа.
"""

import pytest

from rob_box_dialog import knowledge as kn
from rob_box_dialog.command import Busy
from rob_box_dialog_host.command_bridge import CommandModeLLM
from rob_box_dialog_host.tts_voice_registry import PROVIDER_VOICES, role_voices_for
from rob_box_llm.provider import LLMMessage, LLMProvider, ProviderCapabilities


class _Inner(LLMProvider):
    name = "fake"

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(tools=True, tool_choice=True)

    async def complete(self, messages, *, tools=(), settings=None):
        raise NotImplementedError

    async def stream(self, messages, *, tools=(), settings=None):
        raise NotImplementedError
        yield  # pragma: no cover - абстрактный поток, shape его не зовёт


def _limits(voices):
    """Сколько героев модель видит в схеме команды и что о них говорит подсказка."""
    wrapped = CommandModeLLM(_Inner(), busy=lambda: Busy(voices=tuple(voices)))
    messages, tools, _settings = wrapped.shape([LLMMessage(role="system", content="Ты робот.")], (), None)
    command = next(tool["function"] for tool in tools if tool["function"]["name"] == "command")
    cast = command["parameters"]["properties"]["perform"]["properties"]["cast"]
    return cast["maxItems"], "\n".join(str(message.content) for message in messages)


@pytest.mark.parametrize("provider", sorted(PROVIDER_VOICES))
def test_the_model_is_told_how_many_heroes_have_a_voice(provider):
    voices = role_voices_for(provider)
    limit, note = _limits(voices)
    assert limit == min(kn.PERFORM_CAST_MAX, len(voices))
    assert f"≤ {limit}), role_per_segment" in note


def test_chimera_reads_a_tale_for_two_heroes():
    """Рассказчик говорит голосом робота, его в каталоге ролей нет (``plan_host.perform_busy``)."""
    voices = [voice for voice in role_voices_for("chimera") if voice != "chimera_male"]
    assert _limits(voices)[0] == 2


def test_an_unknown_catalogue_keeps_the_common_limit():
    assert _limits(())[0] == kn.PERFORM_CAST_MAX
