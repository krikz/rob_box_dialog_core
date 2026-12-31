"""The client of Chat Completions that replaced the ``openai`` SDK: what the providers rely on, over a fake wire."""

from __future__ import annotations

import asyncio
import copy
import json

import httpx
import pytest

from rob_box_llm import chat_api
from rob_box_llm.chat_api import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    ChatClient,
    InternalServerError,
    RateLimitError,
)

ANSWER = {"id": "1", "model": "m", "choices": [{"index": 0, "finish_reason": "stop", "message": {
    "role": "assistant", "content": "Да.", "tool_calls": [{"id": "c1", "function": {"name": "say", "arguments": "{}"}}]}}],
    "usage": {"prompt_tokens": 7}, "base_resp": {"status_code": 0}}


def _chat(answers, retries=2, **options):
    """A client over the wire that gives ``answers`` one by one; an exception in the list is raised."""
    asked, left = [], list(answers)

    def wire(request):
        asked.append(request)
        answer = left.pop(0) if left else httpx.Response(500)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = ChatClient(base_url="https://api.test/v1/", api_key="key", max_retries=retries,
                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(wire)), **options)
    return client, asked


@pytest.fixture(autouse=True)
def pauses(monkeypatch):
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(chat_api.asyncio, "sleep", sleep)
    return slept


def _ask(client, **more):
    return asyncio.run(client.chat.completions.create(model="m", messages=[{"role": "user", "content": "Ёж?"}], **more))


def test_request_and_the_answer_by_attributes():
    client, asked = _chat([httpx.Response(200, json=ANSWER)], timeout=httpx.Timeout(9.0, connect=3.0))
    reply = _ask(client, stream=False, extra_body={"thinking": {"type": "disabled"}})
    assert str(asked[0].url) == "https://api.test/v1/chat/completions" and asked[0].headers["Authorization"] == "Bearer key"
    assert json.loads(asked[0].content) == {"model": "m", "messages": [{"role": "user", "content": "Ёж?"}], "stream": False,
                                            "thinking": {"type": "disabled"}}
    assert "Ёж".encode() in asked[0].content  # not \\u0401: the prompt is Russian, escaped it is three times longer
    assert asked[0].extensions["timeout"]["connect"] == 3.0
    message = reply.choices[0].message
    assert message.content == "Да." and message.tool_calls[0].function.name == "say" and message.reasoning_content is None
    assert reply.usage.prompt_tokens == 7 and reply.base_resp["status_code"] == 0
    assert copy.deepcopy(reply) == reply == ANSWER


@pytest.mark.parametrize("status, kind", [(400, chat_api.BadRequestError), (401, AuthenticationError),
                                          (403, chat_api.PermissionDeniedError), (422, APIStatusError),
                                          (429, RateLimitError), (503, InternalServerError)])
def test_refusal_is_told_by_its_kind_and_words(status, kind):
    client, _ = _chat([httpx.Response(status, json={"error": {"message": "нельзя", "code": "x"}})] * 3)
    with pytest.raises(kind) as failed:
        _ask(client)
    assert type(failed.value) is kind and failed.value.status_code == status
    assert failed.value.body == {"message": "нельзя", "code": "x"} and "нельзя" in str(failed.value)


def test_what_may_pass_later_is_asked_again_and_the_rest_is_not(pauses):
    busy, down = httpx.Response(429), httpx.ConnectError("нет пути")
    client, asked = _chat([busy, down, httpx.Response(200, json=ANSWER)])
    assert _ask(client).choices[0].message.content == "Да." and len(asked) == 3
    assert 0.375 <= pauses[0] <= 0.5 and 0.75 <= pauses[1] <= 1.0  # each time twice longer, a little at random
    client, asked = _chat([httpx.Response(400), httpx.Response(200, json=ANSWER)])
    with pytest.raises(APIStatusError):
        _ask(client)
    assert len(asked) == 1
    client, asked = _chat([httpx.ReadTimeout("молчит")] * 3, retries=0)
    with pytest.raises(APITimeoutError):
        _ask(client)
    assert len(asked) == 1


def test_the_server_may_say_when_to_come_back(pauses):
    client, _ = _chat([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(429, headers={"retry-after": "Fri"}),
                       httpx.Response(200, json=ANSWER)])
    _ask(client)
    assert pauses[0] == 7 and pauses[1] <= 1.0
    client, asked = _chat([httpx.Response(503, headers={"x-should-retry": "false"})])
    with pytest.raises(InternalServerError):
        _ask(client)
    assert len(asked) == 1


def test_an_answer_that_is_not_json_is_an_error():
    client, _ = _chat([httpx.Response(200, text="<html>Войдите в сеть кафе</html>")])
    with pytest.raises(APIError, match="not a JSON"):
        _ask(client)


# ---------------------------------------------------------------- stream


class Wire(httpx.AsyncByteStream):
    """A body in pieces; an exception among them breaks it. ``closed`` - the client let it go."""

    def __init__(self, *pieces):
        self.pieces, self.read, self.closed = pieces, 0, False

    async def __aiter__(self):
        for piece in self.pieces:
            if isinstance(piece, Exception):
                raise piece
            self.read += 1
            yield piece

    async def aclose(self):
        self.closed = True


def _chunk(text):
    return b"data: " + json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False).encode() + b"\n\n"


def _streamed(wire, take=None):
    """What was heard from the stream - and the error it ended with."""
    async def run():
        client, _ = _chat([httpx.Response(200, stream=wire)])
        stream = await client.chat.completions.create(model="m", messages=[], stream=True)
        heard = []
        try:
            async for chunk in stream:
                heard.append(chunk.choices[0].delta.content)
                if take and len(heard) >= take:
                    await stream.close()
                    break
        except APIError as exc:
            return heard, exc
        return heard, None

    return asyncio.run(run())


def test_stream_is_read_whatever_the_pieces():
    line = "Раз\u2028два"  # this one ends a line for ``str.splitlines``, and in JSON it is an ordinary letter
    body = b": keep-alive\n\n" + _chunk(line) + _chunk("три").replace(b"\n", b"\r\n") + b"data: [DONE]\n\n"
    for size in (1, 3, len(body)):
        wire = Wire(*(body[start:start + size] for start in range(0, len(body), size)))
        assert _streamed(wire) == ([line, "три"], None) and wire.closed
        assert wire.read == len(wire.pieces)  # to the very end: otherwise the connection is thrown away
    assert _streamed(Wire(_chunk("без точки").strip()))[0] == ["без точки"]


def test_stream_left_half_way_is_closed():
    wire = Wire(_chunk("раз"), _chunk("два"), _chunk("три"))
    assert _streamed(wire, take=1) == (["раз"], None) and wire.closed and wire.read < 3


@pytest.mark.parametrize("trouble, kind", [(httpx.ReadTimeout("молчит"), APITimeoutError),
                                           (httpx.RemoteProtocolError("оборвалось"), APIConnectionError),
                                           (b'data: {"error": {"message": "\xd0\xb7\xd0\xb0\xd0\xbd\xd1\x8f\xd1\x82"}}\n\n', APIError)])
def test_stream_that_broke_says_so(trouble, kind):
    wire = Wire(_chunk("раз"), trouble)
    heard, error = _streamed(wire)
    assert heard == ["раз"] and type(error) is kind and wire.closed


def test_server_that_does_not_end_the_body_is_not_waited_for(monkeypatch):
    monkeypatch.setattr(chat_api, "DRAIN_S", 0.02)

    class Endless(Wire):
        async def __aiter__(self):
            yield _chunk("раз") + b"data: [DONE]\n\n"
            await asyncio.Event().wait()

    wire = Endless()
    assert _streamed(wire) == (["раз"], None) and wire.closed


def test_server_that_does_not_stream_sends_the_only_chunk():
    async def heard(body):
        client, _ = _chat([httpx.Response(200, json=body)])
        return [chunk async for chunk in await client.chat.completions.create(model="m", messages=[], stream=True)]

    chunk, = asyncio.run(heard(ANSWER))
    choice = chunk.choices[0]
    assert choice.delta.content == "Да." and choice.finish_reason == "stop" and chunk.usage.prompt_tokens == 7
    assert [(call.index, call.function.name) for call in choice.delta.tool_calls] == [(0, "say")]
    trouble, = asyncio.run(heard({"base_resp": {"status_code": 1008, "status_msg": "insufficient balance"}}))
    assert trouble.choices == [] and trouble.base_resp["status_code"] == 1008


def test_client_is_closed_once():
    client, _ = _chat([])
    assert not client.is_closed()
    asyncio.run(client.close())
    assert client.is_closed()
