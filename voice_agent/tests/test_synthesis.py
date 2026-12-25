import base64
import json
from types import SimpleNamespace

import pytest
from voice_agent.foundation import GatewayError

from voice_agent import synthesis


@pytest.mark.asyncio
async def test_tts_default_preserves_explicit_pins_and_rejects_spoken_reply():
    def item(name, id_, capability="streaming_tts"):
        return {
            "name": name,
            "deployment_id": id_,
            "registry_ready": True,
            "capabilities": [capability],
            "modalities": {"inputs": [["text"]], "outputs": ["audio"]},
        }

    async def discover():
        return [
            item("Kyutai Pocket TTS", "pocket"),
            item("Other", "other"),
            item("LFM", "lfm", "spoken_reply"),
        ]

    gateway = SimpleNamespace(discover=discover)
    assert (await synthesis.choose_tts(gateway))["deployment_id"] == "pocket"
    assert (await synthesis.choose_tts(gateway, "other"))["deployment_id"] == "other"
    with pytest.raises(GatewayError):
        await synthesis.choose_tts(gateway, "lfm")


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", [False, True])
async def test_stream_uses_exact_text_pin_and_validates_pcm(monkeypatch, broken):
    events = iter(
        [
            {"type": "ready", "deployment_id": "pocket", "sample_rate": 16000},
            {
                "type": "audio_output",
                "data": base64.b64encode(b"\x00" if broken else b"\x00\x01").decode(),
            },
            {"type": "audio_output", "data": "AgM="},
            {"type": "done"},
        ]
    )
    sent = []

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def send(self, data):
            sent.append(json.loads(data))

        async def recv(self):
            return json.dumps(next(events))

    def connect(uri, **kwargs):
        assert uri == "ws://127.0.0.1:18000/v1/audio/realtime"
        assert kwargs["subprotocols"] == ["foundation.speech.v1"]
        return Socket()

    monkeypatch.setattr(synthesis.websockets, "connect", connect)
    stream = synthesis.stream_tts(
        SimpleNamespace(origin="http://127.0.0.1:18000", key="test"),
        "pocket",
        "Exact text, please.",
    )
    if broken:
        with pytest.raises(GatewayError, match="invalid or oversized"):
            await anext(stream)
    else:
        assert [frame async for frame in stream] == [
            (16000, b"\x00\x01"),
            (16000, b"\x02\x03"),
        ]
    assert sent == [
        {
            "type": "start",
            "api_key": "test",
            "capability": "streaming_tts",
            "deployment_id": "pocket",
        },
        {"type": "text", "text": "Exact text, please."},
        {"type": "end_input"},
    ]
