"""Ten synthetic multi-turn conversations through DGX only (no default tests).

Run from the repository root with:
  PYTHONPATH=voice_agent/src:scripts .venv/bin/python scripts/dgx_voice_conversation_soak.py
Temporary audio and call state are removed by the isolated runner. JSONL is printed.
The answer key is a lexical smoke check, not an accuracy or prosody rating.
"""

import asyncio
import json
import tempfile
from array import array

import httpx
from dgx_multiturn_latency import replay
from dgx_voice_regression import (
    BYTES_PER_SECOND,
    decode_wav,
    get,
    isolated_server,
    selected,
)
from dotenv import load_dotenv
from smoke_gateway import synthesize
from voice_agent.foundation import FoundationGateway

# label, first voice, speed, gain, [(utterance with optional pauses, required answer terms)]
dialogs = [
    (
        "steady",
        "pocket",
        1,
        1,
        [
            ("Hello.", ()),
            (
                "Explain two differences between computer memory and storage and give one example of each.",
                ("memory", "storage"),
            ),
            ("Which one keeps the files after I turn the computer off?", ("storage",)),
        ],
    ),
    (
        "fast",
        "qwen3",
        1.22,
        1,
        [
            ("What is two plus two?", ("four|4",)),
            ("And what is that answer multiplied by three?", ("twelve|12",)),
            ("Now subtract one from it.", ("eleven|11",)),
        ],
    ),
    (
        "soft",
        "pocket",
        0.95,
        0.25,
        [
            ("Can you hear me?", ()),
            (
                "I need a simple explanation of low rank adaptation for somebody new to machine learning.",
                ("adapt|fine-tun",),
            ),
            ("Can you give me one practical example of using it?", ("adapt|fine-tun",)),
        ],
    ),
    (
        "hesitant",
        "qwen3",
        0.90,
        0.8,
        [
            (
                (
                    "Um, can you explain",
                    0.75,
                    "the difference between a compiler and an interpreter?",
                ),
                ("compil", "interpret"),
            ),
            ("Which one typically runs the code as it reads it?", ("interpret",)),
            ("Thanks, that helps.", ()),
        ],
    ),
    (
        "changing_mind",
        "pocket",
        1.04,
        1,
        [
            (
                (
                    "Tell me about Whisper",
                    0.75,
                    "Actually, tell me how Moshi achieves full duplex interaction.",
                ),
                ("audio", "duplex|stream"),
            ),
            ("What latency did the original Moshi paper report?", ("160", "200")),
            ("What does the second number mean?", ("200",)),
        ],
    ),
    (
        "long_narrative",
        "qwen3",
        0.98,
        1,
        [
            (
                (
                    "I am building an offline voice assistant that should feel like talking to a person. Its first job is to listen carefully and not speak over the user.",
                    0.5,
                    "My machine is a laptop, but it connects to another computer that runs the models. The microphone and speaker are on the laptop.",
                    0.65,
                    "Tell me which part should decide when the user has stopped speaking, and explain why.",
                ),
                ("turn|silence|endpoin",),
            ),
            (
                "Then tell me what happens when I interrupt the answer before it finishes.",
                ("stop|cancel|interrup",),
            ),
            (
                "What should be remembered from that interrupted answer?",
                ("heard|spoken|play|deliver",),
            ),
        ],
    ),
    (
        "two_requests",
        "pocket",
        1.0,
        1,
        [
            (
                ("What is two plus two?", 0.4, "Also, what does LoRA stand for?"),
                ("four|4", "low-rank adaptation|low rank adaptation"),
            ),
            ("Explain the second answer in one sentence.", ("adapt",)),
            ("Now switch topics and explain what a GPU is.", ("graphic|parallel",)),
        ],
    ),
    (
        "drawn_out",
        "qwen3",
        0.82,
        0.8,
        [
            (("What is", 1.25, "the capital of France?"), ("paris",)),
            ("And which country is Rome in?", ("italy",)),
            ("How about Berlin?", ("germany",)),
        ],
    ),
    (
        "unfinished",
        "pocket",
        1,
        1,
        [
            ("Can you compare Moshi with...", ("compar|which|repeat|what",)),
            (
                "I mean compare Moshi and Whisper by what they actually do.",
                ("moshi", "whisper"),
            ),
            ("Which of those is mainly for transcription?", ("whisper",)),
        ],
    ),
    (
        "informal",
        "qwen3",
        1.08,
        0.75,
        [
            (
                "Hey, quick one, why is a process not the same thing as a thread?",
                ("thread", "process"),
            ),
            ("Okay but do they share memory or not?", ("share", "memory")),
            ("Got it. I meant threads within the same process.", ("share", "memory")),
        ],
    ),
]


async def main():
    load_dotenv(".env", override=True)
    g = FoundationGateway()
    all_models = await g.discover()
    roles = {
        key: selected(all_models, None, name, cap)["deployment_id"]
        for key, name, cap in [
            ("vad_id", "silero", "voice_activity_detection"),
            ("turn_id", "livekit", "turn_completion"),
            ("understanding_id", "gemma-4-e2b", "chat"),
        ]
    }
    with tempfile.TemporaryDirectory(prefix="maitreya-spoken-soak-") as path:
        server, port = await isolated_server(path)
        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False
            ) as client:
                for _ in range(80):
                    try:
                        cfg = await get(client, "/api/v1/settings")
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Isolated app did not start")
                (
                    await client.patch(
                        "/api/v1/settings",
                        json={
                            "version": cfg["version"],
                            "event_transport": "inprocess",
                        },
                    )
                ).raise_for_status()
                for label, voice, speed, gain, dialog in dialogs:
                    print(
                        json.dumps(
                            {
                                "dialog": label,
                                "voice": voice,
                                "rate_multiplier": speed,
                                "gain": gain,
                            }
                        ),
                        flush=True,
                    )
                    tts = selected(all_models, None, voice, "streaming_tts")
                    fixtures = {}
                    cases = []
                    for idx, (phrase, terms) in enumerate(dialog, 1):
                        key = f"{label}:{idx}"
                        samples = []
                        parts = (phrase,) if isinstance(phrase, str) else phrase
                        for part in parts:
                            if not isinstance(part, str):
                                samples.append(bytes(round(part * BYTES_PER_SECOND)))
                                continue
                            wav, _ = await synthesize(g, tts, part)
                            src = array("h")
                            src.frombytes(decode_wav(wav))
                            out = array(
                                "h",
                                (
                                    round(src[int(i * speed)] * gain)
                                    for i in range(int(len(src) / speed))
                                ),
                            )
                            samples.append(out.tobytes())
                        fixtures[key] = b"".join(samples)
                        cases.append((key, parts, (), 0))
                    rows = await replay(client, port, roles, fixtures, "delta", cases)
                    checks = [
                        all(
                            any(
                                alt in (row["response"] or "").casefold()
                                for alt in term.split("|")
                            )
                            for term in terms
                        )
                        and bool(row["response"])
                        for row, (_, terms) in zip(rows, dialog)
                    ]
                    print(
                        json.dumps({"verdict": label, "answer_key_match": checks}),
                        flush=True,
                    )
        finally:
            if server.returncode is None:
                server.terminate()
                await asyncio.wait_for(server.wait(), 10)


if __name__ == "__main__":
    asyncio.run(main())
