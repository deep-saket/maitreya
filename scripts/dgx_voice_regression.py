"""Replay synthetic DGX speech through an isolated Maitreya voice WebSocket."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
import random
import socket
import struct
import sys
import tempfile
import wave
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import httpx
import websockets
from dotenv import load_dotenv
from smoke_gateway import synthesize
from voice_agent.foundation import FoundationGateway

FRAME_BYTES = 1280
FRAME_SECONDS = 0.04
BYTES_PER_SECOND = 32000


@dataclass(frozen=True)
class Utterance:
    name: str
    parts: tuple[str | float, ...]
    expected: int = 1
    contains: tuple[str, ...] = ()
    response_type: str | None = None
    minimum_tasks: int = 0
    maximum_tasks: int | None = None
    allow_uncommitted_clarification: bool = False


SCENARIOS = {
    "moshi-dialogue": (
        Utterance(
            "grounded-question",
            ("What latency did the original Moshi paper report?",),
            contains=("160", "200"),
            response_type="GROUNDED_ANSWER",
            minimum_tasks=1,
        ),
        Utterance(
            "ordinal-follow-up",
            ("What does the second number mean?",),
            contains=("200",),
            maximum_tasks=0,
        ),
        Utterance(
            "topic-switch",
            ("How is computer memory different from storage?",),
            contains=("memory", "storage"),
            maximum_tasks=0,
        ),
    ),
    "correction": (
        Utterance(
            "late-correction",
            (
                "Explain the architecture of Salmon.",
                0.8,
                "Actually, how does Moshi achieve full duplex interaction?",
            ),
            response_type="GROUNDED_ANSWER",
            contains=("parallel", "audio"),
            minimum_tasks=1,
            maximum_tasks=1,
        ),
    ),
    "unfinished": (
        Utterance(
            "unfinished-phrase",
            ("Can you compare Moshi with",),
            expected=0,
            maximum_tasks=0,
        ),
        Utterance(
            "resume-after-thinking",
            ("Salmon? I mean, how does Moshi achieve full duplex interaction?",),
            response_type="GROUNDED_ANSWER",
            minimum_tasks=1,
            maximum_tasks=1,
        ),
    ),
    "unsupported": (
        Utterance(
            "action-without-handler",
            ("Book a flight to Mumbai for next Tuesday.",),
            response_type="UNSUPPORTED_REQUEST",
            maximum_tasks=0,
        ),
    ),
    "multiple-objectives": (
        Utterance(
            "two-research-questions",
            (
                (
                    "How does Moshi achieve full duplex interaction? "
                    "And what interaction modes does Qwen Two Audio support?"
                ),
            ),
            response_type="GROUNDED_ANSWER",
            minimum_tasks=2,
            maximum_tasks=2,
        ),
    ),
    "ambiguous": (
        Utterance(
            "missing-reference",
            ("What is its latency?",),
            response_type="CLARIFICATION",
            maximum_tasks=0,
            allow_uncommitted_clarification=True,
        ),
    ),
}


def inter_turn_padding(size_bytes: int, amplitude: int, seed: str) -> bytes:
    """Return exact silence or bounded synthetic room-tone PCM16LE."""
    if size_bytes < 0 or size_bytes % 2 or not 0 <= amplitude <= 1024:
        raise ValueError("Invalid padding size or PCM16 amplitude")
    if not amplitude:
        return bytes(size_bytes)
    rng = random.Random(seed)
    noise = bytearray(size_bytes)
    for position in range(0, size_bytes, 2):
        sample = rng.randint(1, amplitude)
        if rng.getrandbits(1):
            sample = -sample
        struct.pack_into("<h", noise, position, sample)
    return bytes(noise)


def selected(models, override, name, capability):
    matches = [
        model
        for model in models
        if model["registry_ready"]
        and capability in model["capabilities"]
        and (
            model["deployment_id"] == override
            if override
            else name in model["name"].casefold()
        )
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Select exactly one ready {capability} deployment")
    return matches[0]


async def isolated_server(directory):
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    log = Path(directory) / "server.log"
    with log.open("wb") as sink:
        server = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "uvicorn",
            "voice_agent.backend.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            env={
                **os.environ,
                "STUDIO_DB": str(Path(directory) / "isolated.sqlite"),
                "STUDIO_EVENT_TRANSPORT": "inprocess",
            },
            stdout=sink,
            stderr=sink,
        )
    return server, port


def decode_wav(encoded):
    with wave.open(
        io.BytesIO(base64.b64decode(encoded.split(",", 1)[1])), "rb"
    ) as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (
            1,
            2,
            16000,
        ):
            raise ValueError("Expected mono 16 kHz PCM16 synthetic audio")
        return source.readframes(source.getnframes())


async def get(client, route, **kwargs):
    reply = await client.get(route, **kwargs)
    reply.raise_for_status()
    return reply.json()


async def post(client, route, **kwargs):
    reply = await client.post(route, **kwargs)
    reply.raise_for_status()
    return reply.json()


async def collect(ws, wire):
    async for raw in ws:
        event = json.loads(raw)
        if event.get("event_type") != "VAD_WINDOW":
            wire.append((monotonic(), event))


def matching_response(responses, seen, prior_turn_ids):
    choices = [
        response
        for response in responses
        if response["response_id"] not in seen
        and response["turn_id"] not in prior_turn_ids
        and response["response_type"] != "PROVISIONAL_ENGAGEMENT"
        and response["delivery_status"]
        in {"PUBLISHED_UI", "PARTIALLY_PUBLISHED", "ACKNOWLEDGED_UI"}
    ]
    return choices[0] if choices else None


def clarification_text(observed: list[tuple[float, dict]]) -> str | None:
    """Read an emitted, visible clarification; an event name alone is insufficient."""
    for _, event in observed:
        if event.get("event_type") != "VOICE_CLARIFICATION_NEEDED":
            continue
        for key in ("text", "clarification_text", "message"):
            value = event.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


async def conversation(
    client,
    port,
    label,
    turns,
    fixtures,
    models,
    max_wait,
    room_tone_amplitude,
    room_tone_seed,
):
    session = (await post(client, "/api/v1/sessions"))["id"]
    session_query = {"session_id": session}
    wire = []
    seen = set()
    prior_turn_ids = set()
    total_commits = 0
    total_tasks = 0
    sequence = 0
    results = []
    async with websockets.connect(
        f"ws://127.0.0.1:{port}/api/v1/ws/voice/{session}",
        origin="http://127.0.0.1:8000",
        proxy=None,
    ) as ws:
        await ws.send(json.dumps({"type": "start", **models}))
        ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
        if ready.get("type") != "ready":
            raise RuntimeError("Isolated studio did not accept pinned voice roles")
        receiver = asyncio.create_task(collect(ws, wire))
        try:
            for item in turns:
                start_record = len(wire)
                pcm = fixtures[item.name]
                expected_secs = max_wait
                minimum_audio_frames = (len(pcm) + FRAME_BYTES - 1) // FRAME_BYTES
                sent_to = (
                    len(pcm) + int(expected_secs * BYTES_PER_SECOND) + FRAME_BYTES - 1
                ) // FRAME_BYTES
                stream = pcm + inter_turn_padding(
                    sent_to * FRAME_BYTES - len(pcm),
                    room_tone_amplitude,
                    f"{room_tone_seed}:{label}:{item.name}",
                )
                clock = monotonic()
                publication = None
                publication_at = None
                for offset in range(sent_to):
                    await asyncio.sleep(
                        max(0, clock + offset * FRAME_SECONDS - monotonic())
                    )
                    frame = stream[offset * FRAME_BYTES : (offset + 1) * FRAME_BYTES]
                    try:
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "frame",
                                    "sequence": sequence,
                                    "timestamp_ms": sequence * 40,
                                    "data": base64.b64encode(frame).decode(),
                                }
                            )
                        )
                    except websockets.exceptions.ConnectionClosed:
                        await receiver
                        break
                    sequence += 1
                    if offset >= minimum_audio_frames and offset % 12 == 0:
                        live = await get(
                            client, "/api/v1/responses", params=session_query
                        )
                        publication = matching_response(live, seen, prior_turn_ids)
                        if publication:
                            publication_at = monotonic()
                            break
                    if receiver.done():
                        await receiver
                        break
                commits = await get(client, f"/api/v1/sessions/{session}/turns")
                tasks = await get(client, "/api/v1/tasks", params=session_query)
                new_commits = len(commits) - total_commits
                new_tasks = len(tasks) - total_tasks
                total_commits, total_tasks = len(commits), len(tasks)
                prior_turn_ids.update(turn["turn_id"] for turn in commits)
                reply = publication or {}
                if publication:
                    seen.add(reply["response_id"])
                    await post(
                        client,
                        f"/api/v1/responses/{reply['response_id']}/ack",
                        json=session_query,
                    )
                observed = wire[start_record:]
                events = Counter(
                    event["event_type"]
                    for _, event in observed
                    if "event_type" in event
                )
                errors = [
                    event.get("error") or event.get("message")
                    for _, event in observed
                    if event.get("type") == "error" or event.get("error")
                ]
                ephemeral_text = (
                    clarification_text(observed)
                    if item.allow_uncommitted_clarification
                    else None
                )
                ephemeral = bool(ephemeral_text) and publication is None
                expected_commits = 0 if ephemeral else item.expected
                check = {}
                check["commits"] = new_commits == expected_commits
                check["no_transport_or_model_error"] = not errors
                check["expected_publication"] = bool(publication) == bool(
                    expected_commits
                )
                if item.expected == 0:
                    check["explicit_hold"] = bool(
                        events["SILENCE_CONFIRMATION_HELD"]
                        or events["SEMANTIC_UNDERSTANDING_HELD"]
                        or (
                            events["TURN_INCOMPLETE"]
                            and not events["END_OF_TURN_DETECTED"]
                        )
                    )
                if item.response_type:
                    check["response_type"] = (
                        ephemeral or reply.get("response_type") == item.response_type
                    )
                if item.contains:
                    check["reply_terms"] = all(
                        term in reply.get("text_content", "").casefold()
                        for term in item.contains
                    )
                check["task_count"] = item.minimum_tasks <= new_tasks and (
                    item.maximum_tasks is None or new_tasks <= item.maximum_tasks
                )
                check["no_raw_audio_retained"] = not any(
                    turn.get("audio_retained") for turn in commits
                )
                last = next(
                    (t for t in commits if t["turn_id"] == reply.get("turn_id")), {}
                )
                commit_times = [
                    ts
                    for ts, event in observed
                    if event.get("turn")
                    and event["turn"].get("turn_id") == last.get("turn_id")
                ]
                end_speech = clock + len(pcm) / BYTES_PER_SECOND
                row = {
                    "scenario": label,
                    "utterance": item.name,
                    "expected_commits": expected_commits,
                    "uncommitted_clarification": ephemeral_text if ephemeral else None,
                    "new_commits": new_commits,
                    "new_tasks": new_tasks,
                    "response_type": reply.get("response_type"),
                    "response_status": reply.get("response_status"),
                    "text": reply.get("text_content"),
                    "objectives": (last.get("semantic") or {}).get("objectives"),
                    "history_messages": len(
                        (reply.get("context_snapshot") or {}).get("messages", [])
                    ),
                    "events": dict(events),
                    "errors": errors,
                    "checks": check,
                    "speech_end_to_commit_notice_s": round(
                        commit_times[0] - end_speech, 3
                    )
                    if commit_times
                    else None,
                    "speech_end_to_publication_observation_s": round(
                        publication_at - end_speech, 3
                    )
                    if publication_at
                    else None,
                }
                results.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
                if receiver.done():
                    break
        finally:
            if not receiver.done():
                try:
                    await ws.send(json.dumps({"type": "end"}))
                    await asyncio.wait_for(receiver, 5)
                except (TimeoutError, websockets.exceptions.ConnectionClosed):
                    receiver.cancel()
                    await asyncio.gather(receiver, return_exceptions=True)
    return results


async def main(args):
    load_dotenv(".env", override=True)
    gateway = FoundationGateway()
    models = await gateway.discover()
    selected_roles = {
        "vad_id": selected(models, args.vad_id, "silero", "voice_activity_detection"),
        "turn_id": selected(models, args.turn_id, "livekit", "turn_completion"),
        "understanding_id": selected(
            models, args.understanding_id, "gemma-4-e2b", "chat"
        ),
    }
    tts = selected(models, args.tts_id, "pocket", "streaming_tts")
    print(
        json.dumps(
            {
                "models": {
                    key: {"name": m["name"], "deployment_id": m["deployment_id"]}
                    for key, m in {**selected_roles, "synthetic_tts": tts}.items()
                }
            }
        ),
        flush=True,
    )
    cases = {key: SCENARIOS[key] for key in (args.scenario or SCENARIOS)}
    fixtures = {}
    fixture_provenance = {}
    if args.synthetic_dir:
        args.synthetic_dir.mkdir(parents=True, exist_ok=True)
    for items in cases.values():
        for utterance in items:
            key = hashlib.sha256(
                json.dumps([tts["deployment_id"], utterance.parts]).encode()
            ).hexdigest()
            path = args.synthetic_dir / (key + ".wav") if args.synthetic_dir else None
            if path and path.exists():
                audio = "cached," + base64.b64encode(path.read_bytes()).decode()
                fixtures[utterance.name] = decode_wav(audio)
                source = "frozen_fixture"
            else:
                parts = []
                for part in utterance.parts:
                    if isinstance(part, str):
                        audio, _ = await synthesize(gateway, tts, part)
                        parts.append(decode_wav(audio))
                    else:
                        parts.append(bytes(int(part * BYTES_PER_SECOND)))
                pcm = b"".join(parts)
                fixtures[utterance.name] = pcm
                source = "dgx_synthetic"
                if path:
                    with wave.open(str(path), "wb") as output:
                        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        output.writeframes(pcm)
            fixture_provenance[utterance.name] = {
                "source": source,
                "sha256_pcm": hashlib.sha256(fixtures[utterance.name]).hexdigest(),
                "duration_s": len(fixtures[utterance.name]) / BYTES_PER_SECOND,
                "fixture_path": str(path) if path else None,
            }
    print(
        json.dumps(
            {
                "fixtures": fixture_provenance,
                "inter_turn_padding": {
                    "pcm16le_peak": args.room_tone_amplitude,
                    "seed": args.room_tone_seed,
                    "kind": "synthetic_room_tone"
                    if args.room_tone_amplitude
                    else "digital_silence",
                },
            }
        ),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="dgx-voice-regression-") as temp:
        server, port = await isolated_server(temp)
        try:
            rows = []
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False
            ) as client:
                for _ in range(70):
                    try:
                        await get(client, "/api/v1/health")
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Isolated studio did not start")
                if args.mirror_general_prompt:
                    async with httpx.AsyncClient(
                        base_url="http://127.0.0.1:8000", timeout=10, trust_env=False
                    ) as live:
                        profile = await get(
                            live, "/api/v1/prompts/general_conversation"
                        )
                    route = "/api/v1/prompts/general_conversation"
                    draft = await post(
                        client,
                        route + "/versions",
                        json={
                            "template": profile["template"],
                            "change_description": "Isolated DGX audit",
                        },
                    )
                    await post(
                        client, route + "/activate", json={"version": draft["version"]}
                    )
                for label, items in cases.items():
                    rows.extend(
                        await conversation(
                            client,
                            port,
                            label,
                            items,
                            fixtures,
                            {
                                key: model["deployment_id"]
                                for key, model in selected_roles.items()
                            },
                            args.wait_seconds,
                            args.room_tone_amplitude,
                            args.room_tone_seed,
                        )
                    )
            summary = {
                "passed_turns": sum(all(row["checks"].values()) for row in rows),
                "observed_turns": len(rows),
                "expected_turns": sum(map(len, cases.values())),
            }
            print(json.dumps({"summary": summary}), flush=True)
            return 0 if len(set(summary.values())) == 1 else 1
        finally:
            if server.returncode is None:
                server.terminate()
                try:
                    await asyncio.wait_for(server.wait(), 8)
                except TimeoutError:
                    server.kill()
                    await server.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", choices=SCENARIOS)
    parser.add_argument("--mirror-general-prompt", action="store_true")
    parser.add_argument(
        "--synthetic-dir",
        type=Path,
        help="Optionally retain/reuse content-addressed synthetic WAVs for paired tests; never pass a user recording.",
    )
    parser.add_argument(
        "--wait-seconds", type=int, choices=range(10, 46), default=25, metavar="10..45"
    )
    parser.add_argument(
        "--room-tone-amplitude",
        type=int,
        default=0,
        metavar="0..1024",
        choices=range(1025),
        help="Peak PCM16 magnitude for deterministic nonzero noise after each clip; 0 uses exact silence.",
    )
    parser.add_argument("--room-tone-seed", type=int, default=20261218)
    for option in ("vad-id", "turn-id", "understanding-id", "tts-id"):
        parser.add_argument("--" + option)
    raise SystemExit(asyncio.run(main(parser.parse_args())))
