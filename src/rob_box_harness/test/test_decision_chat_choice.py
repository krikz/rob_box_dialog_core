"""Провайдер ``llm_harness`` (OpenAI-совместимый chat) и ``descriptions`` в criteria Jev (ADR-0157 PR-7, #3564).

Сети нет: ``httpx.MockTransport``.
"""

from __future__ import annotations

import asyncio
import json

import pytest

httpx = pytest.importorskip("httpx")

from rob_box_harness.decision.chat_choice import (  # noqa: E402
    API_KEY_ENV,
    API_KEY_ENV_ENV,
    BASE_URL_ENV,
    MODEL_ENV,
    PROVIDER_ENV,
    ChatChoiceProvider,
    chat_choice_from_env,
)
from rob_box_harness.decision.systemone_http import build_request  # noqa: E402
from rob_box_harness.decision.types import (  # noqa: E402
    ChoiceQuestion,
    NoulQuestion,
    ProviderAuthError,
    ProviderConfigError,
    ProviderInvalidResponse,
)

SECRET = "sk-test-DO-NOT-LOG-0123456789"
QUESTIONS = {"pick": ChoiceQuestion("Что играть?", ("a", "b"), {"a": "первый", "b": "второй"})}


def provider(handler):
    def factory(timeout_s):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=timeout_s)

    return ChatChoiceProvider(base_url="https://llm.test/v1", model="m-1", client_factory=factory)


def completion(content, usage=None):
    body = {"choices": [{"message": {"content": content}}]}
    return {**body, "usage": usage} if usage else body


def test_jev_criteria_carry_descriptions_and_default_to_null():
    body = build_request("jev-1.13.0", "s", {**QUESTIONS, "other": ChoiceQuestion("?", ("x", "y"))})
    assert body["questions"]["pick"]["criteria"] == {"a": "первый", "b": "второй"}
    assert body["questions"]["other"]["criteria"] == {"x": None, "y": None}


def test_decide_builds_strict_schema_request_and_parses_answer_and_usage(monkeypatch):
    monkeypatch.setenv(API_KEY_ENV, SECRET)
    seen = {}

    def handler(request):
        seen.update(auth=request.headers["authorization"], url=str(request.url), body=json.loads(request.content))
        return httpx.Response(200, json=completion('{"choice": "b", "confidence": 0.66}',
                                                   {"prompt_tokens": 100, "completion_tokens": 7}))

    decision = asyncio.run(provider(handler).decide({"recent": ["a"]}, QUESTIONS))
    assert seen["url"] == "https://llm.test/v1/chat/completions" and seen["auth"] == f"Bearer {SECRET}"
    body = seen["body"]
    assert body["temperature"] == 0 and body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["properties"]["choice"]["enum"] == ["a", "b"]
    assert "- a: первый" in body["messages"][1]["content"] and '"recent": ["a"]' in body["messages"][1]["content"]
    answer = decision.answers["pick"]
    assert (answer.answer, answer.confidence) == ("b", 0.66)
    assert decision.provider == "llm_harness" and decision.usage == {"input_tokens": 100, "output_tokens": 7}


@pytest.mark.parametrize("content", ["не JSON", '{"choice": "b"}', '{"confidence": 0.5}', "[]"])
def test_malformed_completion_is_invalid(monkeypatch, content):
    monkeypatch.setenv(API_KEY_ENV, SECRET)
    with pytest.raises(ProviderInvalidResponse):
        asyncio.run(provider(lambda r: httpx.Response(200, json=completion(content))).decide("s", QUESTIONS))


def test_only_choice_questions_and_missing_key_and_auth_error(monkeypatch):
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    with pytest.raises(ProviderConfigError) as err:
        asyncio.run(provider(lambda r: httpx.Response(200)).decide("s", QUESTIONS))
    assert SECRET not in str(err.value)
    monkeypatch.setenv(API_KEY_ENV, SECRET)
    with pytest.raises(ProviderInvalidResponse):
        asyncio.run(provider(lambda r: httpx.Response(200)).decide("s", {"q": NoulQuestion("?")}))
    with pytest.raises(ProviderAuthError):
        asyncio.run(provider(lambda r: httpx.Response(401)).decide("s", QUESTIONS))


def test_from_env_needs_base_url_model_and_key():
    """Явный конфиг неизвестного каталогу провайдера: без base_url, модели или ключа — ``None``."""
    full = {PROVIDER_ENV: "custom", BASE_URL_ENV: "https://llm.test/v1", MODEL_ENV: "m", API_KEY_ENV: SECRET}
    built = chat_choice_from_env(full)
    assert built.name == "llm_harness" and built.response_format == "json_schema"
    for missing in (BASE_URL_ENV, MODEL_ENV, API_KEY_ENV):
        assert chat_choice_from_env({k: v for k, v in full.items() if k != missing}) is None


def test_default_provider_is_deepseek_from_the_catalog_with_the_existing_key_and_json_object():
    """#3564: новый секрет не нужен — ключ диалога ``DEEPSEEK_API_KEY``; base_url/модель — из каталога диалога;
    DeepSeek без ``json_schema`` (замер 13.10: 400) — ``json_object``."""
    from rob_box_harness.providers.catalog import LLM_PROVIDER_REGISTRY

    assert chat_choice_from_env({}) is None
    built = chat_choice_from_env({"DEEPSEEK_API_KEY": SECRET})
    preset = LLM_PROVIDER_REGISTRY["deepseek"]
    assert (built.base_url, built.model) == (preset["default_base_url"], preset["default_model"])
    assert built._api_key_env == "DEEPSEEK_API_KEY" and built.response_format == "json_object"
    via = chat_choice_from_env({API_KEY_ENV_ENV: "MY_KEY", "MY_KEY": SECRET, MODEL_ENV: "deepseek-v4-flash"})
    assert via._api_key_env == "MY_KEY" and via.model == "deepseek-v4-flash"
    assert chat_choice_from_env({API_KEY_ENV_ENV: "MY_KEY"}) is None  # переменная названа, но пуста


def bodies_of(monkeypatch, env, **kwargs):
    """Провайдер из ``env`` и список тел запросов, которые он отправил."""
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=completion('{"choice": "a", "confidence": 0.9}'))

    def factory(timeout_s):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=timeout_s)

    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return chat_choice_from_env(env, client_factory=factory, **kwargs), sent


def test_choice_asks_deepseek_not_to_think_like_the_dialog_does(monkeypatch):
    """#3609, замер 24.12: рассуждая, Flash не успевала к сроку выбора 2 с в 5 ответах из 16."""
    from rob_box_llm.providers.deepseek import DeepSeekProvider

    chat, sent = bodies_of(monkeypatch, {"DEEPSEEK_API_KEY": SECRET})
    assert asyncio.run(chat.decide("s", QUESTIONS)).answers["pick"].answer == "a"
    assert sent[0]["thinking"] == {"type": "disabled"} == DeepSeekProvider._ALWAYS_BODY["thinking"]
    assert sent[0]["response_format"] == {"type": "json_object"} and sent[0]["temperature"] == 0


def test_json_answer_thinks_unless_the_caller_is_in_a_hurry(monkeypatch):
    """Слова песни пишутся с рассуждением, как раньше; разбору заказа важнее срок — он просит ``think=False``."""
    chat, sent = bodies_of(monkeypatch, {"DEEPSEEK_API_KEY": SECRET})
    asyncio.run(chat.complete_json("s", "u", {"type": "object"}))
    asyncio.run(chat.complete_json("s", "u", {"type": "object"}, think=False))
    assert "thinking" not in sent[0]
    assert sent[1] == {**sent[0], "thinking": {"type": "disabled"}}


def test_json_answer_can_ask_a_stronger_model_for_a_different_take(monkeypatch):
    """Новую песню хора пишут несколько поэтов разом (rob_box_project#5542): модель сильнее и ответы разные."""
    chat, sent = bodies_of(monkeypatch, {"DEEPSEEK_API_KEY": SECRET})
    asyncio.run(chat.complete_json("s", "u", {"type": "object"}))
    asyncio.run(chat.complete_json("s", "u", {"type": "object"}, temperature=1.0, model="deepseek-v4-pro"))
    assert (sent[0]["temperature"], sent[0]["model"]) == (0, chat.model)
    assert sent[1] == {**sent[0], "temperature": 1.0, "model": "deepseek-v4-pro"}


def test_provider_without_a_known_switch_gets_the_plain_body(monkeypatch):
    """Чем выключать рассуждение, каталог знает не про всех: чужому серверу незнакомого поля не шлём."""
    chat, sent = bodies_of(monkeypatch, {PROVIDER_ENV: "custom", BASE_URL_ENV: "https://llm.test/v1", MODEL_ENV: "m",
                                         API_KEY_ENV: SECRET})
    asyncio.run(chat.decide("s", QUESTIONS))
    asyncio.run(chat.complete_json("s", "u", {"type": "object"}, think=False))
    assert [set(body) for body in sent] == [{"model", "temperature", "messages", "response_format"}] * 2


def test_json_object_request_carries_the_enum_schema_in_the_system_message(monkeypatch):
    monkeypatch.setenv(API_KEY_ENV, SECRET)
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=completion('{"choice": "a", "confidence": 0.9}'))

    def factory(timeout_s):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=timeout_s)

    chat = ChatChoiceProvider(base_url="https://llm.test", model="m", response_format="json_object",
                              client_factory=factory)
    assert asyncio.run(chat.decide("s", QUESTIONS)).answers["pick"].answer == "a"
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"}
    assert '"enum": ["a", "b"]' in body["messages"][0]["content"] and "JSON" in body["messages"][0]["content"]
    with pytest.raises(ProviderConfigError):
        ChatChoiceProvider(base_url="https://llm.test", model="m", response_format="xml")
