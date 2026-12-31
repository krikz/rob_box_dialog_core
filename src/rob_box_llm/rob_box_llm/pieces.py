"""An answer read as the server writes it (0.7.389).

``stream=False`` returns the whole answer or nothing, so a long tale and a dead server look the same, and a watchdog either
cuts the tale off or lets the person wait. Both were found on 31.12.2026. The robot gave up after 10 seconds without the whole
answer, and a tale of 766 tokens takes 8.9. The speaker had no such limit and waited for a minute, twice in a row, for a server
that had picked up and said nothing; besides, it asked the same once more after four seconds, that is for every tale.

Here the answer is streamed and put together into the object ``stream=False`` would have returned. With a prompt of 9.7
thousand tokens the first piece comes in 1.4-1.8 s, so silence shows at once and an answer of any length is heard out. After
it DeepSeek-Flash never pauses longer than 0.5 s; MiniMax-M3 says the first word in 1-3 s, then writes a tool call without a
sound and sends it all at once - 13 s of silence for a thousand tokens. So the longest pause is up to the adapter.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable, Optional

from rob_box_llm.chat_api import APIConnectionError, Reply

_log = logging.getLogger(__name__)

#: Opens the stream of an answer. Comes back when it is time to ask the same once more.
Ask = Callable[[], Awaitable[Any]]
Again = Callable[[], Awaitable[Any]]


class Silence(Exception):
    """The server has not said a word for so long that there is nobody to wait for."""


class _Parts:
    """The pieces heard so far."""

    def __init__(self) -> None:
        self._message, self._calls = Reply(role="assistant"), {}
        self._finish: Optional[str] = None
        self._usage: Any = None

    def add(self, piece: Any) -> None:
        self._usage = getattr(piece, "usage", None) or self._usage  # comes after the answer, in a piece without choices
        choice = piece.choices[0] if piece.choices else None
        self._finish = getattr(choice, "finish_reason", None) or self._finish
        delta = getattr(choice, "delta", None)
        for name in ("content", "reasoning_content"):
            said = getattr(delta, name, None)
            if said and isinstance(said, str):
                self._message[name] = (self._message.get(name) or "") + said
        for call in getattr(delta, "tool_calls", None) or ():
            index = getattr(call, "index", None) or 0
            whole = self._calls.setdefault(index, Reply(id=f"call_{index}", type="function",
                                                        function=Reply(name="", arguments="")))
            whole["id"] = getattr(call, "id", None) or whole["id"]
            for name in ("name", "arguments"):
                whole["function"][name] += getattr(getattr(call, "function", None), name, None) or ""

    def reply(self) -> Reply:
        if self._finish is None:
            raise APIConnectionError(message="The answer broke off.")
        calls = [self._calls[index] for index in sorted(self._calls) if self._calls[index]["function"]["name"]]
        if calls:
            self._message["tool_calls"] = calls
        return Reply(choices=[Reply(index=0, message=self._message, finish_reason=self._finish)], usage=self._usage)


class _Asked:
    """One request and what it has said so far."""

    def __init__(self, ask: Ask, check: Callable[[Any], Any]) -> None:
        self._parts, self._heard_at = _Parts(), 0.0
        #: The first piece has come - ``True``, the request ended without one - ``False``.
        self.spoke: asyncio.Future = asyncio.get_running_loop().create_future()
        self.task = asyncio.ensure_future(self._listen(ask, check))
        self.task.add_done_callback(self._over)

    async def _listen(self, ask: Ask, check: Callable[[Any], Any]) -> Reply:
        stream = await ask()
        try:
            async for piece in stream:
                check(piece)
                self._parts.add(piece)
                self._heard_at = time.monotonic()
                if not self.spoke.done():
                    self.spoke.set_result(True)
        finally:
            await stream.aclose()
        return self._parts.reply()

    def _over(self, task: asyncio.Future) -> None:
        if not self.spoke.done():
            self.spoke.set_result(False)
        if not task.cancelled():
            task.exception()  # nobody may ask for it: the other request has answered

    @property
    def speaks(self) -> bool:
        return self.spoke.done() and self.spoke.result()

    async def out(self, pause_s: float) -> Reply:
        """Hear it out."""
        while not self.task.done():
            left = self._heard_at + pause_s - time.monotonic()
            if left <= 0:
                raise Silence(f"stopped half-way {pause_s:.1f} s ago")
            await asyncio.wait({self.task}, timeout=left)
        return self.task.result()


async def _first_to_speak(asked: list, ask: Ask, silence_s: float, again: Optional[Again], check: Callable) -> None:
    """Wait until one of ``asked`` speaks or all have failed; the second request is added when ``again`` comes back."""
    deadline = time.monotonic() + silence_s
    bell = None if again is None else asyncio.ensure_future(again())
    try:
        while not any(one.speaks for one in asked):
            waiting = {one.spoke for one in asked if not one.spoke.done()}
            if not waiting:
                return
            left = max(0.0, deadline - time.monotonic())
            done, _ = await asyncio.wait(waiting | ({bell} if bell else set()), timeout=left,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise Silence(f"not a word for {silence_s:.1f} s")
            if bell in done:
                bell = None
                asked.append(_Asked(ask, check))
    finally:
        if bell is not None:
            bell.cancel()


async def whole(ask: Ask, silence_s: float, pause_s: float, again: Optional[Again] = None,
                check: Callable[[Any], Any] = lambda piece: None, name: str = "llm") -> Reply:
    """The whole answer. ``ask`` opens its stream, ``check`` sees every piece and may raise.

    Not a word for ``silence_s`` seconds, or a pause longer than ``pause_s`` after the first one - :class:`Silence`. Not a
    word yet when ``again`` comes back - the same is asked once more, and whoever speaks first is heard out. A request that
    failed is not asked again: that is up to the caller. The requests dropped are cancelled and not waited for - on a dead
    line that takes long too (rob_box_project#2939)."""
    began, asked = time.monotonic(), [_Asked(ask, check)]
    try:
        await _first_to_speak(asked, ask, silence_s, again, check)
        speaker = next((one for one in asked if one.speaks), asked[0])  # nobody - the first one tells what has failed
        for one in asked:
            if one is not speaker:
                one.task.cancel()
        if len(asked) > 1 and speaker.speaks:
            _log.warning("%s: молчал, спросил ещё раз — ответил %s запрос, %.1f с", name,
                         "первый" if speaker is asked[0] else "второй", time.monotonic() - began)
        return await speaker.out(pause_s)
    finally:
        for one in asked:
            one.task.cancel()
