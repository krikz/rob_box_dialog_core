"""DeepSeek через MiniMax: одна настройка ``DEEPSEEK_VIA`` переводит туда всех, кто зовёт DeepSeek.

28.12.2026 счёт DeepSeek опустел посреди дня. Дом читается при импорте, поэтому значения снимаем в отдельном процессе.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys

import pytest

from rob_box_llm.errors import RateLimitError
from rob_box_llm.providers.deepseek import HOMES, VIA_ENV, DeepSeekProvider, deepseek_home

SNAPSHOT = """
import json
from rob_box_dialog.degrade import select_mode
from rob_box_harness.core.assembly import AgentSpec, _default_balance_checkers
from rob_box_harness.decision.chat_choice import chat_choice_from_env
from rob_box_harness.providers import build_deepseek_provider
from rob_box_harness.providers.catalog import LLM_PROVIDER_REGISTRY, build_provider

entry = LLM_PROVIDER_REGISTRY["deepseek"]
choice = chat_choice_from_env()
print(json.dumps({
    "url": entry["default_base_url"], "model": entry["default_model"], "key": entry["env_key_var"],
    "writer": entry["writer_model"], "probes": sorted(_default_balance_checkers(AgentSpec(name="x"))),
    "chain": str(build_provider("deepseek")._inner._client.base_url),
    "direct": build_deepseek_provider()._inner._default_model,
    "choice": [choice.base_url, choice.model, choice.response_format],
    "mode": select_mode(build_provider("deepseek").capabilities),
}))
"""


def _values(**settings: str) -> dict:
    kept = {name: value for name, value in os.environ.items()
            if name not in (VIA_ENV, "DEEPSEEK_API_KEY", "MINIMAX_API_KEY") and not name.startswith("LLM_HARNESS")}
    done = subprocess.run([sys.executable, "-c", SNAPSHOT], env={**kept, **settings}, capture_output=True, text=True,
                          encoding="utf-8", timeout=120, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.splitlines()[-1])


def test_one_setting_moves_everyone_and_needs_only_the_minimax_key():
    got = _values(**{VIA_ENV: "minimax", "MINIMAX_API_KEY": "k"})
    assert (got["url"], got["model"], got["key"]) == ("https://api.minimax.io/v1", "DeepSeek-Flash", "MINIMAX_API_KEY")
    assert got["chain"].rstrip("/") == "https://api.minimax.io/v1" and got["direct"] == "DeepSeek-Flash"
    assert got["choice"] == ["https://api.minimax.io/v1", "DeepSeek-Flash", "json_object"]
    assert got["writer"] == "", "deepseek-v4-pro там отвечает 400: слова песен пишет обычная модель"
    assert got["probes"] == [], "подписка: счёта, который можно спросить, нет"
    assert got["mode"] == "tool_offered", "tool_choice сервер MiniMax не исполняет"


def test_without_the_setting_deepseek_answers_as_before():
    got = _values(DEEPSEEK_API_KEY="k")
    assert got["url"] == got["chain"].rstrip("/") == "https://api.deepseek.com"
    assert (got["model"], got["key"], got["writer"]) == ("deepseek-flash", "DEEPSEEK_API_KEY", "deepseek-v4-pro")
    assert got["probes"] == ["deepseek"] and got["mode"] == "tool_choice"


def test_the_address_decides_not_the_setting():
    """Колонка держит оба дома сразу и адрес передаёт сама, без :data:`VIA_ENV`."""
    there = DeepSeekProvider(api_key="k", base_url="https://api.minimax.io/v1/").capabilities
    here = DeepSeekProvider(api_key="k", base_url="https://api.deepseek.com").capabilities
    assert (there.tool_choice, there.json_mode, there.tools) == (False, False, True)
    assert (here.tool_choice, here.json_mode, here.tools) == (True, True, True)


def test_a_typo_is_loud_and_does_not_stop_the_robot(caplog):
    with caplog.at_level(logging.ERROR):
        assert deepseek_home({VIA_ENV: "minmax"}) is HOMES["deepseek"]
    assert VIA_ENV in caplog.text and "minmax" in caplog.text
    assert deepseek_home({VIA_ENV: " MiniMax "}) is HOMES["minimax"]


def test_a_refusal_inside_a_200_answer_is_an_error():
    """MiniMax отвечает 200 и на кончившуюся квоту: без разбора робот принял бы это за пустой ответ модели."""
    provider = DeepSeekProvider(api_key="k")
    with pytest.raises(RateLimitError):
        provider._post_process_response({"base_resp": {"status_code": 1008, "status_msg": "insufficient balance"}})
    fine = {"base_resp": {"status_code": 0, "status_msg": ""}}
    assert provider._post_process_response(fine) is fine
