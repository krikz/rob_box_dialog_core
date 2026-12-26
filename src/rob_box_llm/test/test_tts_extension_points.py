"""Порт адаптера голоса (ADR-0160 §2.5): что обещает ``BaseTTSProvider`` и что заполняет MiniMax.

Поведение MiniMax (запросы, поток, ошибки) проверяет ``test_minimax_tts_provider.py`` и соседи; здесь — форма порта:
адаптер, который переписал только обязательное, получает честные умолчания, а ``isinstance(x, TTSProvider)`` верен.
"""

from __future__ import annotations

import abc
import asyncio
from typing import Any

import httpx
import pytest

from rob_box_llm import (
    BaseTTSProvider,
    MiniMaxTTSProvider,
    TTSCapabilities,
    TTSProvider,
    TTSVoice,
)
from rob_box_llm.providers.minimax_tts import _build_payload
from rob_box_llm.tts import FakeTTSProvider, TTSSettings


# Sentinel constants — use the same shape the conftest uses, but
# duplicated here so the extension-points tests do NOT need to load
# the conftest (and can run on their own if the test layout changes).
_FAKE_KEY = "extpoints-fake-key"
_FAKE_GROUP = "g-EXTPOINTS-FAKE-0000-0000-0000-000000000000"


def _stub_provider(**kwargs: Any) -> MiniMaxTTSProvider:
    """Build a provider that doesn't open a socket on construction.

    Mirrors ``conftest.minimax_provider`` — injecting a placeholder
    client keeps the constructor cheap (no httpx connection pool).
    """
    kwargs.setdefault("api_key", _FAKE_KEY)
    kwargs.setdefault("group_id", _FAKE_GROUP)
    kwargs.setdefault(
        "client",
        httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(retries=0)),
    )
    return MiniMaxTTSProvider(**kwargs)


# ===========================================================================
# 1. BaseTTSProvider + value objects — contract tests
# ===========================================================================


class TestBaseTTSProviderContract:
    """``BaseTTSProvider`` IS-A ``TTSProvider`` and the ABC machinery works."""

    def test_base_is_subclass_of_tts_provider(self):
        # Backward-compat promise: every existing call site that
        # type-annotates ``TTSProvider`` must keep working unchanged.
        # If someone removes the inheritance this assertion catches
        # it before any test that uses a BaseTTSProvider subtype.
        assert issubclass(BaseTTSProvider, TTSProvider)

    def test_cannot_instantiate_base_directly(self):
        # BaseTTSProvider is abstract — its ``_build_request_payload``
        # method has no implementation, so instantiation must raise.
        with pytest.raises(TypeError):
            BaseTTSProvider()  # noqa: F841 — intentional instantiation

    def test_subclass_missing_payload_method_cannot_instantiate(self):
        # Subclasses that forget the mandatory hook fail at construction.
        class _Forgetting(BaseTTSProvider):
            name = "forgetful"

        with pytest.raises(TypeError):
            _Forgetting()  # noqa: F841

    def test_complete_subclass_instantiates(self):
        # Sanity check: a minimal but complete subclass DOES instantiate.
        # The base has TWO abstract surface areas — ``_build_request_payload``
        # (its own hook) and ``synthesize`` / ``stream`` (inherited from
        # TTSProvider). Both must be overridden.
        from rob_box_llm.tts import TTSAudio, TTSChunk, TTSFormat

        class _Complete(BaseTTSProvider):
            name = "complete"

            def _build_request_payload(self, text, settings, voice_meta):
                return {"text": text}

            async def synthesize(self, text, *, settings=None):
                return TTSAudio(samples=b"\x00\x00", sample_rate=16_000, format=TTSFormat.PCM)

            async def stream(self, text, *, settings=None):
                yield TTSChunk(finish_reason="stop")

        p = _Complete()
        assert isinstance(p, TTSProvider)
        assert p.name == "complete"
        # Умолчания честные: ничего не умеет, текст отдаёт как есть.
        assert p.capabilities() == TTSCapabilities()
        assert p.prepare("20%", beat_s=0.5) == "20%"

    def test_subclass_must_be_abc(self):
        # The base must remain an ABC — otherwise the mandatory
        # ``_build_request_payload`` becomes a silent NotImplementedError
        # at first call, which is exactly the failure mode we wanted
        # to prevent by introducing the base class.
        assert issubclass(BaseTTSProvider, abc.ABC)
        # ``_build_request_payload`` specifically carries @abc.abstractmethod.
        assert (
            getattr(
                BaseTTSProvider._build_request_payload,
                "__isabstractmethod__",
                False,
            )
            is True
        )


class TestTTSCapabilitiesDefaults:
    """``TTSCapabilities()`` is honest: every flag ``False``."""

    def test_all_flags_default_to_false(self):
        caps = TTSCapabilities()
        assert caps.streaming is False
        assert caps.voice_cloning is False
        assert caps.ssml is False
        assert caps.pronunciation_dict is False
        assert caps.audio_format_pcm is False
        assert caps.audio_format_mp3 is False
        assert caps.audio_format_ogg is False
        assert caps.custom_endpoint is False

    def test_frozen(self):
        caps = TTSCapabilities(streaming=True)
        with pytest.raises((AttributeError, Exception)):  # FrozenInstanceError
            caps.streaming = False  # type: ignore[misc]


class TestTTSVoiceFrozenAndExtras:
    """``TTSVoice.extra`` is locked against post-construction mutation."""

    def test_extra_is_readonly(self):
        v = TTSVoice(id="x", name="X", language="en", extra={"k": 1})
        # Either MappingProxyType (preferred) or another read-only view
        # is acceptable — the contract is "cannot mutate".
        with pytest.raises(TypeError):
            v.extra["k"] = 2  # type: ignore[index]

    def test_frozen(self):
        v = TTSVoice(id="x", name="X", language="en")
        with pytest.raises((AttributeError, Exception)):
            v.id = "y"  # type: ignore[misc]


class TestBaseHttpClientFactory:
    """``BaseTTSProvider._http_client_factory()`` returns an httpx.AsyncClient."""

    def test_default_factory_returns_async_client(self):
        # A subclass without an override should still get a usable client.
        from rob_box_llm.tts import TTSAudio, TTSChunk, TTSFormat

        class _Minimal(BaseTTSProvider):
            name = "minimal"

            def _build_request_payload(self, text, settings, voice_meta):
                return {"text": text}

            async def synthesize(self, text, *, settings=None):
                return TTSAudio(samples=b"\x00\x00", sample_rate=16_000, format=TTSFormat.PCM)

            async def stream(self, text, *, settings=None):
                yield TTSChunk(finish_reason="stop")

        p = _Minimal()
        client = p._http_client_factory()
        try:
            assert isinstance(client, httpx.AsyncClient)
        finally:
            asyncio.run(client.aclose())


# ===========================================================================
# 2. MiniMaxTTSProvider — the migration target
# ===========================================================================


class TestMiniMaxTTSProviderMigration:
    """The existing provider now inherits from BaseTTSProvider."""

    def test_is_a_base_tts_provider(self):
        # The migration promise: MiniMaxTTSProvider IS-A BaseTTSProvider.
        assert issubclass(MiniMaxTTSProvider, BaseTTSProvider)

    def test_is_a_tts_provider_for_backward_compat(self):
        # Backward-compat: the public TTSProvider contract is unchanged.
        assert issubclass(MiniMaxTTSProvider, TTSProvider)

    def test_fake_tts_provider_is_NOT_a_base_subclass(self):
        # FakeTTSProvider is the original P0.5 impl. It does NOT migrate
        # to BaseTTSProvider — only the second opt-in provider triggers
        # the migration. Document the asymmetry so a future cleanup
        # doesn't accidentally "fix" it.
        assert not issubclass(FakeTTSProvider, BaseTTSProvider)
        assert issubclass(FakeTTSProvider, TTSProvider)

    def test_instance_passes_isinstance_both(self, minimax_provider):
        # Real instances must satisfy both type annotations —
        # ``TTSProvider``-typed call sites keep working, and any
        # future ``BaseTTSProvider``-typed call site can also accept them.
        assert isinstance(minimax_provider, BaseTTSProvider)
        assert isinstance(minimax_provider, TTSProvider)


class TestMiniMaxTTSProviderCapabilities:
    """``capabilities()`` returns a documented TTSCapabilities."""

    def test_returns_tts_capabilities(self, minimax_provider):
        caps = minimax_provider.capabilities()
        assert isinstance(caps, TTSCapabilities)

    def test_minimax_capability_flags(self, minimax_provider):
        caps = minimax_provider.capabilities()
        # MiniMax T2A v2 advertises streaming + PCM/MP3 + voice cloning.
        assert caps.streaming is True
        assert caps.voice_cloning is True
        assert caps.audio_format_pcm is True
        assert caps.audio_format_mp3 is True
        # SSML and OGG are NOT supported — flags must be honest.
        assert caps.ssml is False
        assert caps.audio_format_ogg is False
        # No custom endpoint — MiniMax is cloud-only as far as we model it.
        assert caps.custom_endpoint is False

    def test_pronunciation_dict_is_a_typed_field(self, minimax_provider):
        # ``pronunciation_dict`` was added to TTSSettings in issue #1780
        # and the MiniMax provider now forwards it as a top-level T2A v2
        # payload key. The capability flag flips to ``True`` — this test
        # is the canary that keeps the contract honest: if a future PR
        # accidentally drops the field or the forwarding, this assertion
        # surfaces the regression.
        caps = minimax_provider.capabilities()
        assert caps.pronunciation_dict is True

    def test_pronunciation_dict_typed_field_propagates_to_payload(self, minimax_provider):
        # MiniMax-shaped pronunciation_dict — issue #1780.
        s = TTSSettings(
            voice="v",
            pronunciation_dict={"tone": ["Alice/ˈælɪs", "Bob/bɑb"]},
        )
        payload = _build_payload(
            "hi", s, stream=False, default_voice="v", default_model="m"
        )
        assert payload["pronunciation_dict"] == {"tone": ["Alice/ˈælɪs", "Bob/bɑb"]}

    def test_pronunciation_dict_via_extra_still_works(self, minimax_provider):
        # Backwards-compat: pre-#1780 callers forwarded pronunciation_dict
        # via ``settings.extra``. We still accept that path so existing
        # dialog_node / voice configs keep working without changes.
        s = TTSSettings(
            voice="v",
            extra={"pronunciation_dict": {"phoneme": ["a/ɑ"]}},
        )
        payload = _build_payload(
            "hi", s, stream=False, default_voice="v", default_model="m"
        )
        assert payload["pronunciation_dict"] == {"phoneme": ["a/ɑ"]}

    def test_pronunciation_dict_typed_field_wins_over_extra(self, minimax_provider):
        # If both paths are used, the typed field wins — sending two
        # conflicting payloads to the API would invite a 400.
        s = TTSSettings(
            voice="v",
            pronunciation_dict={"tone": ["typed/táɪpt"]},
            extra={"pronunciation_dict": {"tone": ["extra/ɛkstrə"]}},
        )
        payload = _build_payload(
            "hi", s, stream=False, default_voice="v", default_model="m"
        )
        assert payload["pronunciation_dict"] == {"tone": ["typed/táɪpt"]}

    def test_pronunciation_dict_omitted_when_unset(self, minimax_provider):
        # Backwards-compat: no field set → no ``pronunciation_dict`` key
        # in payload. This is the default behaviour that the user should
        # see when nothing is configured (issue #1780 acceptance).
        s = TTSSettings(voice="v")
        payload = _build_payload(
            "hi", s, stream=False, default_voice="v", default_model="m"
        )
        assert "pronunciation_dict" not in payload


class TestMiniMaxTTSProviderHttpClientFactory:
    """``_http_client_factory()`` returns an httpx.AsyncClient with timeout."""

    def test_returns_async_client(self, minimax_provider):
        client = minimax_provider._http_client_factory()
        assert isinstance(client, httpx.AsyncClient)

    def test_uses_provider_timeout(self):
        p = _stub_provider(timeout=12.5)
        client = p._http_client_factory()
        try:
            # httpx exposes the timeout via ``timeout`` (object) or
            # ``_timeout`` (raw float). Either is acceptable — the
            # important thing is the configured value flowed through.
            timeout_obj = client.timeout
            assert timeout_obj.connect == 12.5 or timeout_obj.read == 12.5
        finally:
            asyncio.run(client.aclose())


class TestMiniMaxTTSProviderBuildRequestPayload:
    """``_build_request_payload`` delegates to the module-level helper."""

    def test_delegates_to_module_helper(self, minimax_provider):
        # The hook MUST return the same dict shape the public
        # synthesize()/stream() build via the module-level helper —
        # otherwise the contract drifts and tests that pin the shape
        # of one but not the other start failing in confusing ways.
        settings = TTSSettings(voice="Calm_Woman", language="ru", speed=1.0)
        from_hook = minimax_provider._build_request_payload("hi", settings, None)
        from_helper = _build_payload(
            "hi",
            settings,
            stream=False,
            default_voice=minimax_provider._default_voice,
            default_model=minimax_provider._default_model,
        )
        assert from_hook == from_helper

    def test_no_network_or_io(self, minimax_provider, mock_minimax_http):
        # The hook MUST be pure — no HTTP, no logging of secrets, no
        # global state mutation. Tested in isolation without any
        # transport mocking needed (the empty respx router would raise
        # if anything tried to reach the wire).
        settings = TTSSettings(voice="Calm_Woman")
        minimax_provider._build_request_payload("hello", settings, None)
        assert not mock_minimax_http.routes
