"""Matched, isolated DGX replay: cumulative vs delta partial snapshots."""

import argparse
import asyncio
import base64
import json
import tempfile
from time import monotonic

import httpx
import websockets
from dgx_voice_regression import (
    BYTES_PER_SECOND,
    FRAME_BYTES,
    FRAME_SECONDS,
    decode_wav,
    get,
    isolated_server,
    post,
    selected,
)
from dotenv import load_dotenv
from smoke_gateway import synthesize
from voice_agent.foundation import FoundationGateway

CASES = [
    ("greeting", ("Hello.",), (), 0),
    (
        "grounding",
        ("What latency did the original Moshi paper report?",),
        ("160", "200"),
        1,
    ),
    ("follow_up", ("What does the second number mean?",), ("200",), 0),
    (
        "correction",
        (
            "Explain the architecture of Salmon.",
            0.8,
            "Actually, how does Moshi achieve full duplex interaction?",
        ),
        ("audio",),
        1,
    ),
    (
        "long_multiple",
        (
            "First, explain what low rank adaptation means. Then tell me one concrete example of when you would use it to adapt a large language model.",
            0.65,
            "Finally, explain how that is different from quantization.",
        ),
        ("quantization",),
        0,
    ),
    (
        "topic_shift",
        ("How is computer memory different from storage?",),
        ("memory", "storage"),
        0,
    ),
    ("reference", ("What is its latency?",), (), 0),
]


async def receive(socket, events):
    async for message in socket:
        item = json.loads(message)
        if item.get("type") == "assistant_audio":
            item.pop("data", None)
        if item.get("event_type") != "VAD_WINDOW":
            events.append((monotonic(), item))


async def replay(client, port, models, fixtures, mode, cases):
    sid = (await post(client, "/api/v1/sessions"))["id"]
    events, played, completed = [], set(), set()
    results = []
    sequence = 0
    async with websockets.connect(
        f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sid}",
        origin="http://127.0.0.1:8000",
        proxy=None,
    ) as socket:
        await socket.send(
            json.dumps(
                {
                    "type": "start",
                    "retain_call": True,
                    "speak_replies": True,
                    "snapshot_input_mode": mode,
                    **models,
                }
            )
        )
        assert json.loads(await socket.recv())["type"] == "ready"
        receiver = asyncio.create_task(receive(socket, events))
        try:
            for case, _, terms, min_tasks in cases:
                last_seq = len(events)
                pcm = fixtures[case]
                frame_total = (len(pcm) + FRAME_BYTES - 1) // FRAME_BYTES + 18 * 25
                clock = monotonic()
                audio_end = clock + len(pcm) / BYTES_PER_SECOND
                first = None
                for index in range(frame_total):
                    await asyncio.sleep(
                        max(0, clock + index * FRAME_SECONDS - monotonic())
                    )
                    frame = pcm[index * FRAME_BYTES : (index + 1) * FRAME_BYTES].ljust(
                        FRAME_BYTES, b"\0"
                    )
                    await socket.send(
                        json.dumps(
                            {
                                "type": "frame",
                                "sequence": sequence,
                                "timestamp_ms": sequence * 40,
                                "data": base64.b64encode(frame).decode(),
                            }
                        )
                    )
                    sequence += 1
                    if monotonic() >= audio_end:
                        spoken = next(
                            (
                                (t, e)
                                for t, e in events[last_seq:]
                                if e.get("type") == "assistant_audio"
                                and e.get("kind") == "reply"
                                and e.get("playback_id") not in played
                            ),
                            None,
                        )
                        if spoken:
                            first = spoken
                            played.add(spoken[1]["playback_id"])
                            # Exercise the measured gateway-to-browser report contract
                            # without calling this a real browser scheduling sample.
                            break
                    if any(
                        event.get("type") == "assistant_audio_unavailable"
                        for _, event in events[last_seq:]
                    ):
                        break
                    if receiver.done():
                        await receiver
                        break
                await asyncio.sleep(0.1)
                detail = await get(client, f"/api/v1/calls/{sid}")
                resp = await get(
                    client, "/api/v1/responses", params={"session_id": sid}
                )
                fresh = [
                    r
                    for r in resp
                    if r.get("response_id") not in completed
                    and r.get("delivery_status")
                    in {"PUBLISHED_UI", "ACKNOWLEDGED_UI", "PARTIALLY_PUBLISHED"}
                ]
                for row in fresh:
                    completed.add(row["response_id"])
                    await post(
                        client,
                        f"/api/v1/responses/{row['response_id']}/ack",
                        json={"session_id": sid},
                    )
                text = fresh[0]["text_content"] if fresh else None
                recent = detail["turns"][-1] if detail["turns"] else {}
                steps = [
                    e
                    for e in recent.get("steps", [])
                    if e["kind"] != "VOICE_AUDIO_STREAM_DONE"
                ]
                stage = [
                    (e["kind"], e["at_ms"], e.get("duration_ms"))
                    for e in steps
                    if e["kind"]
                    in {
                        "PAUSE_CANDIDATE",
                        "TURN_CHECK_REQUESTED",
                        "TURN_MODEL_RESULT",
                        "TURN_CHECK_UNAVAILABLE",
                        "SILENCE_CONFIRMATION_REQUESTED",
                        "INFER_COMPLETED",
                        "TURN_COMMITTED",
                        "DISPATCH_HANDLER_COMPLETED",
                        "BUILD_RESPONSE_STATE_COMPLETED",
                        "PUBLISH_RESPONSE_STATE_COMPLETED",
                        "VOICE_TTS_REQUESTED",
                        "VOICE_REPLY_AUDIO_STARTED",
                    }
                ]
                partial = [
                    [
                        (e["state"].get(k))
                        for k in (
                            "snapshot_input_start_ms",
                            "snapshot_input_end_ms",
                            "snapshot_input_mode",
                        )
                    ]
                    for e in steps
                    if e["kind"] == "VOICE_SNAPSHOT_STARTED"
                ]
                row = {
                    "mode": mode,
                    "case": case,
                    "input_s": len(pcm) / BYTES_PER_SECOND,
                    "first_reply_pcm_s": round(first[0] - audio_end, 3)
                    if first
                    else None,
                    "response": text,
                    "terms_match": all(t in (text or "").casefold() for t in terms),
                    "expected_min_tasks": min_tasks,
                    "reply_source": recent.get("reply_source"),
                    "objectives": recent.get("objectives"),
                    "partial_ranges": partial,
                    "interim_speech": [
                        {"kind": e["kind"], "text": e["state"].get("text")}
                        for e in steps
                        if e["kind"]
                        in {"VOICE_ACK_AUDIO_STARTED", "VOICE_PROGRESS_AUDIO_STARTED"}
                    ],
                    "stages": stage,
                    "errors": [
                        e.get("message")
                        for _, e in events[last_seq:]
                        if e.get("type") in {"error", "assistant_audio_unavailable"}
                    ],
                }
                print(json.dumps(row, ensure_ascii=False), flush=True)
                results.append(row)
                # Record where the last utterance and the next one separate.
                if first is None:
                    await asyncio.sleep(0.1)
        finally:
            if not receiver.done():
                await socket.send(json.dumps({"type": "end"}))
                await asyncio.wait_for(receiver, 5)
    return results


async def main(modes, case_names):
    load_dotenv(".env", override=True)
    gateway = FoundationGateway()
    models = await gateway.discover()
    roles = {
        key: selected(models, None, name, capability)["deployment_id"]
        for key, name, capability in (
            ("vad_id", "silero", "voice_activity_detection"),
            ("turn_id", "livekit", "turn_completion"),
            ("understanding_id", "gemma-4-e2b", "chat"),
        )
    }
    tts = selected(models, None, "pocket", "streaming_tts")
    fixtures = {}
    cases = [c for c in CASES if not case_names or c[0] in case_names]
    for key, parts, _, _ in cases:
        samples = []
        for part in parts:
            if isinstance(part, str):
                wav, _ = await synthesize(gateway, tts, part)
                samples.append(decode_wav(wav))
            else:
                samples.append(bytes(round(part * BYTES_PER_SECOND)))
        fixtures[key] = b"".join(samples)
    with tempfile.TemporaryDirectory(prefix="dgx-multiturn-latency-") as directory:
        server, port = await isolated_server(directory)
        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", timeout=8, trust_env=False
            ) as client:
                for _ in range(80):
                    try:
                        await get(client, "/api/v1/health")
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Isolated Maitreya did not start")
                cfg = await get(client, "/api/v1/settings")
                response = await client.patch(
                    "/api/v1/settings",
                    json={"version": cfg["version"], "event_transport": "inprocess"},
                )
                response.raise_for_status()
                for mode in modes:
                    await replay(client, port, roles, fixtures, mode, cases)
        finally:
            if server.returncode is None:
                server.terminate()
                await asyncio.wait_for(server.wait(), 10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", action="append", choices=("cumulative", "delta"))
    parser.add_argument("--case", action="append", choices=[case[0] for case in CASES])
    args = parser.parse_args()
    asyncio.run(main(args.mode or ["cumulative", "delta"], args.case))
