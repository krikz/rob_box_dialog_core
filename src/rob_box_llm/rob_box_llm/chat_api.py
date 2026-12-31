"""The one endpoint the providers need: OpenAI-compatible Chat Completions over ``httpx``.

It replaces the ``openai`` SDK. The providers called a single method of it, ``chat.completions.create``, and paid for the
rest: with ``pydantic`` it took 24 MB of memory and 0.5-0.7 s of start-up on a PC, 18 MB of flash and about three seconds
of start-up on the speaker (measured 31.12.2026, rob_box_project docs/research/2026-12-31-dialog-core-in-rust.md).

Kept from the SDK, because the callers rely on it: the names and the tree of its errors, two retries of a request that
may pass the second time (with the server's ``Retry-After``), a stream closed by ``close`` and by the end of iteration,
the connection returned to the pool after ``[DONE]``. Dropped: validation - what the server sent is read as it is, and a
field it did not send is ``None``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from types import SimpleNamespace
from typing import Any, AsyncIterator, Mapping, Optional, Union

import httpx

_log = logging.getLogger(__name__)

#: Retries of the client itself; the harness passes 0 and retries where it is seen in the journal (rob_box_project#2939).
MAX_RETRIES = 2
#: Seconds before the first retry and the longest pause; the longest pause the server may ask for.
RETRY_S, RETRY_MOST_S, RETRY_AFTER_MOST_S = 0.5, 8.0, 120.0
#: A server that sent ``[DONE]`` ends the body at once: longer than this we do not wait for it, s.
DRAIN_S = 1.0


class APIError(Exception):
    """The server or the way to it failed. ``body`` - what it said, already without the outer ``error``."""

    def __init__(self, message: str, request: Optional[httpx.Request] = None, *, body: Any = None) -> None:
        super().__init__(message)
        self.message, self.request, self.body = message, request, body


class APIConnectionError(APIError):
    def __init__(self, *, message: str = "Connection error.", request: Optional[httpx.Request] = None) -> None:
        super().__init__(message, request)


class APITimeoutError(APIConnectionError):
    def __init__(self, request: Optional[httpx.Request] = None) -> None:
        super().__init__(message="Request timed out.", request=request)


class APIStatusError(APIError):
    """HTTP 4xx or 5xx."""

    def __init__(self, message: str, *, response: httpx.Response, body: Any = None) -> None:
        super().__init__(message, response.request, body=body)
        self.response, self.status_code = response, response.status_code


class BadRequestError(APIStatusError):
    """400."""


class AuthenticationError(APIStatusError):
    """401."""


class PermissionDeniedError(APIStatusError):
    """403."""


class RateLimitError(APIStatusError):
    """429."""


class InternalServerError(APIStatusError):
    """5xx."""


_BY_STATUS = {400: BadRequestError, 401: AuthenticationError, 403: PermissionDeniedError, 429: RateLimitError}


class Reply(dict):
    """An object of the answer, read by attributes: ``reply.choices[0].message.content``. Not sent - ``None``."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return self.get(name)


def _read(raw: Union[str, bytes]) -> Any:
    return json.loads(raw, object_hook=Reply)


def _answer(response: httpx.Response) -> Reply:
    try:
        reply = _read(response.content)
    except ValueError:
        reply = None
    if not isinstance(reply, Reply):
        raise APIError(f"the answer is not a JSON object: {response.text[:200]!r}", response.request, body=response.text)
    return reply


def _status_error(response: httpx.Response) -> APIStatusError:
    said = response.text.strip()
    try:
        body = json.loads(said)
        message = f"Error code: {response.status_code} - {body}"
    except ValueError:
        body, message = said, said or f"Error code: {response.status_code}"
    kind = _BY_STATUS.get(response.status_code, InternalServerError if response.status_code >= 500 else APIStatusError)
    return kind(message, response=response, body=body.get("error", body) if isinstance(body, dict) else body)


def _may_pass_later(response: httpx.Response) -> bool:
    said = response.headers.get("x-should-retry")
    if said in ("true", "false"):
        return said == "true"
    return response.status_code in (408, 409, 429) or response.status_code >= 500


def _pause(attempt: int, response: Optional[httpx.Response]) -> float:
    """How long to wait before the next try: as the server asked, otherwise twice longer each time, up to a quarter less
    at random."""
    for name, part in (("retry-after-ms", 1000.0), ("retry-after", 1.0)):
        try:
            asked = float(response.headers.get(name, "")) / part if response is not None else 0.0
        except ValueError:
            continue
        if 0 < asked <= RETRY_AFTER_MOST_S:
            return asked
    return min(RETRY_S * 2 ** min(attempt, 10), RETRY_MOST_S) * (1 - 0.25 * random.random())


def _in_one_piece(answer: Reply) -> Reply:
    """The whole answer as a piece of a stream: ``message`` becomes ``delta``, the calls get their numbers."""
    choices = []
    for choice in answer.choices or ():
        delta = Reply(choice.message or {})
        delta["tool_calls"] = [Reply(call, index=index) for index, call in enumerate(delta.tool_calls or ())]
        choices.append(Reply(choice, delta=delta))
    return Reply(answer, choices=choices)


class Stream:
    """A streamed answer: ``async for chunk in stream``. Left half-way it must be closed - ``close``, ``aclose``. A server
    that does not stream sends the answer whole - it comes as the only chunk; so does an error envelope."""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self._chunks = self._read()

    def __aiter__(self) -> AsyncIterator[Reply]:
        return self

    async def __anext__(self) -> Reply:
        return await self._chunks.__anext__()

    async def close(self) -> None:
        await self._chunks.aclose()
        await self.response.aclose()

    aclose = close

    async def _read(self) -> AsyncIterator[Reply]:
        request, raw = self.response.request, self.response.aiter_bytes()
        try:
            if "json" in self.response.headers.get("content-type", ""):
                await self.response.aread()
                yield _in_one_piece(_answer(self.response))
                return
            async for data in _events(raw):
                if data.startswith(b"[DONE]"):
                    await _drained(raw)
                    return
                chunk = _read(data)
                error = chunk.get("error") if isinstance(chunk, dict) else None
                if error:
                    told = error.get("message") if isinstance(error, dict) else None
                    raise APIError(told if isinstance(told, str) and told else "An error occurred during streaming",
                                   request, body=error)
                yield chunk
        except httpx.TimeoutException as exc:
            raise APITimeoutError(request=request) from exc
        except httpx.TransportError as exc:
            raise APIConnectionError(request=request) from exc
        finally:
            await self.response.aclose()


async def _events(raw: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Server-sent events: the data of each. Lines are split by hand: ``aiter_lines`` also breaks at U+2028, and that one
    is legal inside a JSON string. Lines that start with a colon are a heartbeat."""
    rest, data = b"", []
    async for piece in raw:
        *lines, rest = (rest + piece).split(b"\n")
        for line in lines:
            line = line.rstrip(b"\r")
            if line.startswith(b"data:"):
                data.append(line[5:].lstrip(b" "))
            elif not line and data:
                yield b"\n".join(data)
                data = []
    if rest.startswith(b"data:"):
        data.append(rest[5:].strip())
    if data:
        yield b"\n".join(data)


async def _drained(raw: AsyncIterator[bytes]) -> None:
    """Read the body to its end: only then the connection goes back to the pool and the next turn needs no new one."""

    async def rest() -> None:
        async for _ in raw:
            pass

    try:
        await asyncio.wait_for(rest(), DRAIN_S)
    except (asyncio.TimeoutError, httpx.TransportError):
        pass  # the answer is whole already


class ChatClient:
    """``client.chat.completions.create(model=…, messages=…, stream=…, extra_body=…)`` - :class:`Reply` or
    :class:`Stream`."""

    def __init__(self, *, base_url: str, api_key: str, timeout: Union[float, httpx.Timeout, None] = 600.0,
                 max_retries: int = MAX_RETRIES, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.base_url, self.api_key, self.timeout, self.max_retries = base_url.rstrip("/"), api_key, timeout, max_retries
        self._client = http_client or httpx.AsyncClient(follow_redirects=True)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, *, extra_body: Optional[Mapping[str, Any]] = None, **body: Any) -> Union[Reply, Stream]:
        stream = bool(body.get("stream"))
        content = json.dumps({**body, **(extra_body or {})}, ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")
        attempt = 0
        while True:
            request = self._client.build_request(
                "POST", f"{self.base_url}/chat/completions", content=content, timeout=self.timeout,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                         "Accept": "application/json", "User-Agent": "rob-box-dialog"})
            response, cause = None, None
            try:
                response = await self._client.send(request, stream=stream)
                if response.is_success:
                    return Stream(response) if stream else _answer(response)
                await response.aread()
                error: APIError = _status_error(response)
            except httpx.TimeoutException as exc:
                error, cause = APITimeoutError(request=request), exc
            except httpx.TransportError as exc:
                error, cause = APIConnectionError(request=request), exc
            if attempt >= self.max_retries or response is not None and cause is None and not _may_pass_later(response):
                raise error from cause
            pause = _pause(attempt, response)
            attempt += 1
            _log.info("Retrying request to /chat/completions in %.2f seconds: %s", pause, error)
            await asyncio.sleep(pause)

    def is_closed(self) -> bool:
        return self._client.is_closed

    async def close(self) -> None:
        await self._client.aclose()
