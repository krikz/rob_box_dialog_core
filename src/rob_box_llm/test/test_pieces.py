"""An answer read as the server writes it: a long one is heard out, a silent server is found out at once."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from rob_box_llm.chat_api import ChatClient
from rob_box_llm.errors import AuthError, RateLimitError, SilentProviderError, TimeoutError
from rob_box_llm.provider import LLMMessage
from rob_box_llm.providers.deepseek import DeepSeekProvider
from rob_box_llm.providers.minimax import MiniMaxProvider

#: The watchdog of the tests, s; a pause that is no silence; the server that has hung.
SILENCE_S, PAUSE_S, HANG = 0.3, 0.1, 30.0


def _event(delta=None, finish=None, **more) -> dict:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if delta is not None else [], **more}


def _call(arguments: str, **named) -> dict:
    return {"role": "assistant", "tool_calls": [{"index": 0, **named, "function": {**named.pop("function", {}),
                                                                                "arguments": arguments}}]}


#: As DeepSeek-Flash at MiniMax sent it on 31.12.2026: the name first, the arguments in pieces, the usage after the end.
SAID = [_event(_call("", id="call_1", type="function", function={"name": "command"})),
        _event(_call('{"speech": "Да всё отлич')), _event(_call('но!"}'), finish="tool_calls"),
        _event(usage={"prompt_tokens": 9660, "completion_tokens": 62, "total_tokens": 9722}, base_resp={"status_code": 0})]
HELLO = [_event({"content": "При"}), _event({"content": "вет."}, finish="stop")]


class Wire(httpx.AsyncByteStream):
    """The body of an answer: events, a number is a pause, an exception breaks it. ``closed`` - when it was let go."""

    def __init__(self, *said) -> None:
        self.said, self.closed = said, 0.0

    async def __aiter__(self):
        for one in said_to_the_end(self.said):
            if isinstance(one, float):
                await asyncio.sleep(one)
            elif isinstance(one, Exception):
                raise one
            else:
                yield one

    async def aclose(self) -> None:
        self.closed = self.closed or time.monotonic()


def said_to_the_end(said):
    for one in said:
        yield b"data: " + json.dumps(one, ensure_ascii=False).encode() + b"\n\n" if isinstance(one, dict) else one
    yield b"data: [DONE]\n\n"


def _asked(*answers, kind=DeepSeekProvider, **patience):
    """Ask once: the answer or the error, how long it took, the requests and the bodies. ``answers`` go one to a request."""
    left, requests, bodies = list(answers), [], []

    def wire(request):
        requests.append(json.loads(request.content))
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        bodies.append(Wire(*answer))
        return httpx.Response(200, stream=bodies[-1])

    async def ask():
        client = ChatClient(base_url="https://api.test/v1", api_key="key", max_retries=0,
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(wire)))
        began = time.monotonic()
        try:
            return await kind(client=client).complete([LLMMessage(role="user", content="Ёж?")], silence_s=SILENCE_S, **patience)
        except Exception as exc:  # noqa: BLE001 - the tests look at the error too
            return exc
        finally:
            took.append(time.monotonic() - began)
            await asyncio.sleep(0)  # the requests dropped have a moment to let go

    took: list = []
    return asyncio.run(ask()), took[0], requests, bodies


def _after(seconds: float):
    return lambda: asyncio.sleep(seconds)


def test_the_pieces_make_the_answer_that_used_to_come_whole():
    answer, _, requests, bodies = _asked(SAID)
    assert [(call.id, call.name, dict(call.arguments)) for call in answer.tool_calls] == [
        ("call_1", "command", {"speech": "Да всё отлично!"})]
    assert answer.content == "" and answer.finish_reason == "tool_calls"
    assert answer.usage == {"prompt_tokens": 9660, "completion_tokens": 62, "total_tokens": 9722}
    assert requests[0]["stream"] is True and requests[0]["stream_options"] == {"include_usage": True}
    assert bodies[0].closed


def test_several_calls_and_thoughts_are_not_mixed_up():
    calls = [{"index": 1, "id": "b", "function": {"name": "two", "arguments": "{}"}},
             {"index": 0, "id": "a", "function": {"name": "one", "arguments": '{"x": 1}'}}]
    answer, *_ = _asked([_event({"reasoning_content": "Думаю."}), _event({"content": "Вот.", "tool_calls": calls}),
                         _event({}, finish="tool_calls")])
    assert answer.content == "Вот." and [(call.id, call.name) for call in answer.tool_calls] == [("a", "one"), ("b", "two")]
    assert answer.raw.choices[0].message.reasoning_content == "Думаю."


def test_a_long_answer_is_heard_out():
    """The robot gave up after ten seconds without the whole answer; a tale of 766 tokens takes 8.9."""
    tale = [one for piece in "Жили-были" for one in (PAUSE_S, _event({"content": piece}))]
    answer, took, requests, _ = _asked([*tale, _event({}, finish="stop")], again=_after(SILENCE_S))
    assert answer.content == "Жили-были" and took > 2 * SILENCE_S
    assert len(requests) == 1, "the one who speaks is not asked again"


@pytest.mark.parametrize("said", [[HANG], [HELLO[0], HANG]], ids=["at the start", "half-way"])
def test_silence_is_found_out_at_once(said):
    """31.12.2026: the server picked up and said nothing, the speaker waited for a minute."""
    error, took, _, bodies = _asked(said)
    assert isinstance(error, SilentProviderError) and isinstance(error, TimeoutError) and error.provider == "deepseek"
    assert SILENCE_S * 0.9 < took < SILENCE_S + 1.0 and bodies[0].closed


def test_minimax_may_write_a_tool_call_without_a_sound():
    """31.12.2026: the first word in a second and a half, then ten seconds of silence, and the whole tale at once."""
    said = [_event({"role": "assistant", "content": ""}), 2 * SILENCE_S, *SAID]
    answer, _, requests, _ = _asked(said, kind=MiniMaxProvider, again=_after(PAUSE_S))
    assert [call.name for call in answer.tool_calls] == ["command"] and len(requests) == 1, "he has spoken - not asked again"
    assert isinstance(_asked(said)[0], SilentProviderError), "DeepSeek writes aloud: silence half-way is the end"


def test_the_silent_one_is_asked_again_and_the_first_to_speak_answers():
    answer, took, requests, bodies = _asked([HANG], [HELLO[0], PAUSE_S, HELLO[1]], again=_after(PAUSE_S))
    assert answer.content == "Привет." and requests[0] == requests[1] and took < SILENCE_S
    assert 0 < bodies[0].closed < bodies[1].closed - PAUSE_S / 2, "let go at the first word of the other, not at the last"
    answer, _, requests, bodies = _asked([2 * PAUSE_S, *HELLO], [HANG], again=_after(PAUSE_S))
    assert answer.content == "Привет." and len(requests) == 2 and bodies[1].closed, "the first may still be the first"


def test_both_are_silent():
    error, took, requests, bodies = _asked([HANG], [HANG], again=_after(PAUSE_S))
    assert isinstance(error, SilentProviderError) and len(requests) == 2 and took < SILENCE_S + 1.0
    assert all(body.closed for body in bodies)


def test_a_failure_is_told_at_once_and_is_not_asked_again():
    error, took, requests, _ = _asked(httpx.Response(401, json={"error": {"message": "ключ"}}), again=_after(PAUSE_S))
    assert isinstance(error, AuthError) and len(requests) == 1 and took < PAUSE_S


def test_a_failure_of_one_of_the_two_waits_for_the_other():
    answer, *_ = _asked([2 * PAUSE_S, *HELLO], httpx.ConnectError("нет пути"), again=_after(PAUSE_S))
    assert answer.content == "Привет."
    error, *_ = _asked([2 * PAUSE_S, httpx.ReadError("обрыв")], httpx.Response(401), again=_after(PAUSE_S))
    assert type(error) is TimeoutError, "both failed - the first one tells why"


def test_an_answer_that_broke_off_is_not_an_answer():
    for end in (httpx.ReadError("обрыв"), b""):
        error, *_ = _asked([HELLO[0], end])
        assert type(error) is TimeoutError, "may pass the second time"


def test_minimax_tells_its_trouble_inside_the_answer():
    trouble = _event(base_resp={"status_code": 1008, "status_msg": "insufficient balance"})
    error, *_ = _asked([trouble], kind=MiniMaxProvider)
    assert type(error) is RateLimitError and "1008" in str(error)


def test_the_one_who_changed_his_mind_does_not_wait():
    """Barge-in: the person speaks again, the turn is cancelled - and so is the request."""
    bodies = []

    async def ask():
        def wire(_request):
            bodies.append(Wire(HELLO[0], HANG))
            return httpx.Response(200, stream=bodies[-1])

        client = ChatClient(base_url="https://api.test/v1", api_key="key", max_retries=0,
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(wire)))
        turn = asyncio.ensure_future(DeepSeekProvider(client=client).complete(
            [LLMMessage(role="user", content="Ёж?")], silence_s=HANG, again=_after(HANG)))
        await asyncio.sleep(PAUSE_S)
        turn.cancel()
        with pytest.raises(asyncio.CancelledError):
            await turn
        await asyncio.sleep(0.01)

    asyncio.run(ask())
    assert len(bodies) == 1 and bodies[0].closed


def test_without_a_watchdog_nothing_has_changed():
    whole = {"choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Да."}}]}
    seen = []

    def wire(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=whole)

    client = ChatClient(base_url="https://api.test/v1", api_key="key",
                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(wire)))
    answer = asyncio.run(DeepSeekProvider(client=client).complete([LLMMessage(role="user", content="Ёж?")]))
    assert answer.content == "Да." and seen[0]["stream"] is False and "stream_options" not in seen[0]
