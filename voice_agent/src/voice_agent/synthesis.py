"""Bounded exact-text synthesis over the pinned Foundation speech route."""

import asyncio
import base64
import binascii
import json
from collections.abc import AsyncIterator
from urllib.parse import urlsplit, urlunsplit

import websockets
from websockets.exceptions import WebSocketException

from .foundation import GatewayError

MAX_TEXT = 2048
DEFAULT_NAME = "kyutai pocket tts"


async def choose_tts(gateway, deployment_id=None) -> dict:
    try:
        models = await asyncio.wait_for(gateway.discover(), 5)
    except TimeoutError as exc:
        raise GatewayError("Speech deployment discovery timed out.") from exc
    compatible = [
        m
        for m in models
        if m.get("deployment_id")
        and m.get("registry_ready")
        and "streaming_tts" in m.get("capabilities", [])
        and ["text"] in m.get("modalities", {}).get("inputs", [])
        and "audio" in m.get("modalities", {}).get("outputs", [])
    ]
    if deployment_id is not None:
        compatible = [m for m in compatible if m["deployment_id"] == deployment_id]
    else:
        defaults = [
            m for m in compatible if m.get("name", "").casefold() == DEFAULT_NAME
        ]
        if defaults:
            compatible = defaults
    if len(compatible) != 1:
        raise GatewayError("Select exactly one ready text-to-speech deployment.")
    return compatible[0]


async def stream_tts(
    gateway, deployment_id: str, text: str
) -> AsyncIterator[tuple[int, bytes]]:
    if (
        not deployment_id
        or not isinstance(text, str)
        or not text.strip()
        or len(text) > MAX_TEXT
    ):
        raise GatewayError(
            "Speech needs a pinned deployment and 1–2048 text characters."
        )
    origin = urlsplit(gateway.origin)
    if origin.scheme != "https" and not (
        origin.scheme == "http" and origin.hostname in {"127.0.0.1", "::1", "localhost"}
    ):
        raise GatewayError("A non-loopback speech gateway must use HTTPS.")
    uri = urlunsplit(
        (
            "wss" if origin.scheme == "https" else "ws",
            origin.netloc,
            "/v1/audio/realtime",
            "",
            "",
        )
    )
    clock = asyncio.get_running_loop()
    deadline = clock.time() + 60
    try:
        async with websockets.connect(
            uri,
            subprotocols=["foundation.speech.v1"],
            open_timeout=5,
            close_timeout=1,
            max_size=512 * 1024,
        ) as ws:

            async def send(payload):
                await asyncio.wait_for(ws.send(json.dumps(payload)), 5)

            async def receive():
                remain = deadline - clock.time()
                if remain <= 0:
                    raise TimeoutError
                raw = await asyncio.wait_for(ws.recv(), min(12, remain))
                event = json.loads(raw)
                if not isinstance(event, dict):
                    raise TypeError
                if event.get("type") == "error":
                    raise GatewayError("The selected speech worker returned an error.")
                return event

            await send(
                {
                    "type": "start",
                    "api_key": gateway.key,
                    "capability": "streaming_tts",
                    "deployment_id": deployment_id,
                }
            )
            ready = await receive()
            rate = ready.get("sample_rate")
            if (
                ready.get("type") != "ready"
                or ready.get("deployment_id") != deployment_id
                or type(rate) is not int
                or not 8000 <= rate <= 96000
                or ready.get("channels", 1) != 1
                or ready.get("encoding", "pcm_s16le") not in {"pcm_s16le", "pcm16"}
            ):
                raise GatewayError(
                    "Speech gateway did not confirm the expected audio format and deployment."
                )
            await send({"type": "text", "text": text})
            await send({"type": "end_input"})
            total = 0
            while True:
                event = await receive()
                kind = event.get("type")
                if kind == "done":
                    if total == 0:
                        raise GatewayError("The speech stream completed without audio.")
                    return
                if kind != "audio_output":
                    raise GatewayError("Unexpected speech gateway event.")
                if (
                    event.get("sample_rate", rate) != rate
                    or event.get("channels", 1) != 1
                ):
                    raise GatewayError(
                        "The speech worker changed audio format mid-stream."
                    )
                pcm = base64.b64decode(event.get("data", ""), validate=True)
                total += len(pcm)
                if not pcm or len(pcm) % 2 or total > rate * 2 * 180:
                    raise GatewayError(
                        "The speech worker returned invalid or oversized PCM audio."
                    )
                yield rate, pcm
    except TimeoutError as exc:
        raise GatewayError("The speech stream timed out.") from exc
    except (OSError, WebSocketException, ValueError, TypeError, binascii.Error) as exc:
        raise GatewayError(
            "The speech stream disconnected or returned invalid data."
        ) from exc
