"""Explicit real-model checks. Never invoked by the normal deterministic test suite."""

import asyncio
import base64
import io
import json
import struct
import time
import wave
from pathlib import Path

import websockets
from dotenv import load_dotenv
from voice_agent.contracts import Input, Settings
from voice_agent.foundation import FoundationGateway
from voice_agent.storage import now, redact


async def synthesize(gateway, model, text):
    uri = (
        gateway.origin.replace("https://", "wss://").replace("http://", "ws://")
        + "/v1/audio/realtime"
    )
    chunks = []
    async with asyncio.timeout(60):
        async with websockets.connect(
            uri, subprotocols=["foundation.speech.v1"], max_size=4 * 1024 * 1024
        ) as ws:
            await ws.send(
                json.dumps(
                    {
                        "type": "start",
                        "api_key": gateway.key,
                        "capability": "streaming_tts",
                        "deployment_id": model["deployment_id"],
                    }
                )
            )
            ready = json.loads(await ws.recv())
            if (
                ready.get("type") != "ready"
                or ready.get("deployment_id") != model["deployment_id"]
            ):
                raise ValueError("TTS deployment did not confirm readiness.")
            rate = ready["sample_rate"]
            await ws.send(json.dumps({"type": "text", "text": text}))
            await ws.send(json.dumps({"type": "end_input"}))
            async for raw in ws:
                event = json.loads(raw)
                if event.get("type") == "audio_output":
                    chunks.append(base64.b64decode(event["data"]))
                if event.get("type") == "error":
                    raise ValueError("Foundation TTS test failed.")
                if event.get("type") == "done":
                    break
            else:
                raise ValueError("TTS stream did not flush.")
    pcm = b"".join(chunks)
    if not pcm:
        raise ValueError("TTS returned no audio.")
    samples = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)
    output = []
    for i in range(int(len(samples) * 16000 / rate)):
        pos = i * rate / 16000
        left = int(pos)
        right = min(left + 1, len(samples) - 1)
        output.append(
            round(samples[left] + (samples[right] - samples[left]) * (pos - left))
        )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(struct.pack("<" + "h" * len(output), *output))
    return "data:audio/wav;base64," + base64.b64encode(buffer.getvalue()).decode(), len(
        output
    ) / 16000


async def main():
    load_dotenv(".env")
    gateway = FoundationGateway()
    models = await gateway.discover()
    report = {
        "checked_at": now(),
        "kind": "real Foundation gateway smoke checks; not benchmark accuracy",
        "checks": [],
    }
    text = "Find a train from Mumbai to Delhi tomorrow. My budget is below two thousand rupees."
    chat = next(
        m for m in models if m["registry_ready"] and "chat" in m["capabilities"]
    )
    for mode in ("text", "synthetic_audio"):
        started = time.monotonic()
        try:
            if mode == "text":
                item = Input(text=text, deployment_id=chat["deployment_id"])
            else:
                tts = next(
                    m
                    for m in models
                    if m["registry_ready"]
                    and "streaming_tts" in m["capabilities"]
                    and "Pocket" in m["name"]
                )
                audio, duration = await synthesize(gateway, tts, text)
                item = Input(
                    audio=audio, deployment_id=chat["deployment_id"], boundary="upload"
                )
                report["audio_fixture"] = {
                    "source": "Synthetic test speech from Foundation gateway; never assistant playback",
                    "generator": tts["name"],
                    "generator_deployment_id": tts["deployment_id"],
                    "duration_seconds": duration,
                    "retained": False,
                    "format": "16 kHz mono PCM16 WAV",
                }
            output = await gateway.understand(item, Settings(), {"version": "empty-v1"})
            report["checks"].append(
                {
                    "name": mode,
                    "status": "passed",
                    "model": output["model"]["name"],
                    "deployment_id": output["model"]["deployment_id"],
                    "gateway_request_id": output["gateway_request_id"],
                    "duration_ms": round((time.monotonic() - started) * 1000),
                    "inference_ms": output["latency_ms"],
                    "semantic": output["semantic"],
                }
            )
            if mode == "synthetic_audio":
                for term, cap in [("silero", "vad"), ("livekit", "turn_completion")]:
                    model = next(
                        m
                        for m in models
                        if m["registry_ready"] and term in m["name"].lower()
                    )
                    t = time.monotonic()
                    try:
                        result = await gateway.speech(
                            Input(audio=audio, deployment_id=model["deployment_id"]),
                            cap,
                        )
                        report["checks"].append(
                            {
                                "name": cap,
                                "status": "passed",
                                "deployment_id": model["deployment_id"],
                                "duration_ms": round((time.monotonic() - t) * 1000),
                                "result": result,
                            }
                        )
                    except Exception as error:  # noqa: BLE001 — smoke harness records independent check failures
                        report["checks"].append(
                            {"name": cap, "status": "failed", "error": str(error)}
                        )
        except Exception as error:  # noqa: BLE001 — smoke harness records independent check failures
            report["checks"].append(
                {"name": mode, "status": "failed", "error": str(error)}
            )
    Path("docs/model-smoke-results.json").write_text(
        json.dumps(redact(report), indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "checks": [
                    {
                        k: v
                        for k, v in c.items()
                        if k in ("name", "status", "duration_ms", "error")
                    }
                    for c in report["checks"]
                ]
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
