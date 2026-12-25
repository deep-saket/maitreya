# Voice latency: matched multi-turn DGX replay

## Method
Seven scripted English utterances in one conversation per arm: greeting, Moshi source question, ordinal follow-up, mid-turn correction, an approximately 11-second multi-part question, a topic change, and a pronoun follow-up. The same generated PCM was reused across cumulative and delta modes; both used the same model deployments, an isolated temporary SQLite app with in-process events, and the same full-audio final validation. The next turn starts soon after first reply audio; this intentionally stresses interruption and does not measure listening to the complete spoken answer. One run per arm is not a latency distribution. A missing first PCM may be a TTS failure or a listener that never committed. “First audio” here means first reply PCM at the replay client, not sound measured at a physical speaker.

## Findings
- The long question selected 34.25 seconds across cumulative partials and 13.75 seconds across delta partials (60% less). Slices include requests started then canceled; this is audio selected for submission, not GPU time or KV reuse. Both kept the same three objectives. Both incorrectly routed the general LoRA/quantization question to catalogue-only handling.
- First reply PCM after test clip end: greeting 3.49 s cumulative / 3.52 s delta; the correction 10.99 s / 10.53 s. This is no strong evidence of lower user-visible latency. Neither arm answered the ordinal follow-up correctly. Both sometimes carried a held question into the next topic. The delta run also showed a schema error on `entities`, holding an otherwise distinct topic until the following utterance.
- Example long-turn path: acoustic check timed out after 3.01 s; another 0.51 s before long-pause fallback; fallback listener took 2.88 s; text generation took 1.39 s. Where TTS returned audio, example first-reply frame intervals ranged 0.16–0.45 s from starting synthesis. TTS sometimes failed after progress/ack was interrupted, although text had already appeared.
- On the critical path: quiet confirmation, acoustic check, final understanding, committed routing, reply writing, and first synthesized audio. Grounded replies also depend on verified task output. Partial understanding, eligible read-only lookup, and TTS route discovery can overlap listening. Do not simply sum overlapping spans. Prioritize a bounded endpoint strategy and speculate only on reversible work; do not start speaking or execute side effects before validity is known.
- The new speech arbiter waits for the canceled progress stream to release its connection before opening final speech. This small serialization is intentional: the long replay found failures when opening the second stream immediately. The browser reports scheduling delay only, not speaker output. The per-turn timing table records both milestones separately.

## Reproduce
`PYTHONPATH=voice_agent/src .venv/bin/python scripts/dgx_multiturn_latency.py` (use repeated `--case` flags for a narrower test). No user voice or live call database is used.

## Public references
- [Full-Duplex-Bench v3](https://arxiv.org/abs/2604.04847): disfluencies, turn timing, and tool correctness should be assessed separately.
- [ECHO matched-contrast benchmark](https://arxiv.org/abs/2609.17360): test the same interruption or backchannel under different prior dialogue contexts.
- [LiveKit turn-taking tuning](https://docs.livekit.io/agents/logic/turns/tuning/): preemptive generation can overlap confirmed-turn waiting, at the cost of discarding stale work.
