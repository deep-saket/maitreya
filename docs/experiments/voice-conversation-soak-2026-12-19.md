# Voice conversation soak and interruption, 2026-12-19

Models ran on DGX Spark. Isolated Maitreya process, one new call per scenario, real microphone-frame protocol, synthetic Pocket and Qwen-family voices. Tone coverage is approximate: rate, signal level, explicit pauses and disfluencies, not human accent or emotion. The next utterance can start after the first reply frame, which exercises overlap and can influence subsequent turns.

Baseline: 10 conversations completed, 30 spoken prompts. Longest fixture 28.9 seconds (long_narrative:1).
First reply PCM: median 5.36 seconds, range 2.83 to 7.60, across 25 measurable utterances. Not hardware speaker output. Negative offsets and missing PCM excluded. A negative offset means output started before the nominal end of the fixture, which may contain internal or trailing silence. Missing PCM does not necessarily mean no text reply.

| Stage | Samples | Median ms | Max ms |
|---|---:|---:|---:|
| TURN_CHECK_REQUESTED | 40 | 457 | 610 |
| TURN_MODEL_RESULT | 28 | 1606 | 2698 |
| TURN_CHECK_UNAVAILABLE | 6 | 3010 | 3021 |
| SILENCE_CONFIRMATION_REQUESTED | 14 | 472 | 1355 |
| INFER_COMPLETED | 29 | 964 | 1456 |
| BUILD_RESPONSE_STATE_COMPLETED | 25 | 562 | 1435 |
| VOICE_REPLY_AUDIO_STARTED | 27 | 239 | 366 |

Stages use distinct subsets; medians should not be added.

## Conversation results

| Scenario | Spoken prompts | With a written reply | With nonnegative PCM timing | Lexical smoke check |
|---|---:|---:|---:|---:|
| steady | 3 | 3 | 3 | 3/3 |
| fast | 3 | 3 | 2 | 1/3 |
| soft | 3 | 3 | 3 | 2/3 |
| hesitant | 3 | 3 | 3 | 2/3 |
| changing_mind | 3 | 2 | 1 | 2/3 |
| long_narrative | 3 | 3 | 3 | 1/3 |
| two_requests | 3 | 3 | 3 | 1/3 |
| drawn_out | 3 | 3 | 3 | 3/3 |
| unfinished | 3 | 0 | 1 | 0/3 |
| informal | 3 | 3 | 3 | 3/3 |

The answer-key smoke check uses substrings. It is not an accuracy rating or a semantic judgment.

## Targeted replay after fixes

| Replay | Written reply | First PCM (s) |
|---|---|---:|
| retest-follow-up:1 | Two plus two equals four. | 5.285 |
| retest-follow-up:2 | That answer multiplied by three is twelve. | 4.78 |
| retest-follow-up:3 | Subtracting one from twelve gives you eleven. | 5.724 |

## Barge-in
- DGX microphone-frame replay: 651 ms from beginning of injected speech to targeted WebSocket stop; no old audio frames followed. The stop receipt used fixture counts and was visible in Call history.
- Separate Chromium WebAudio test: scheduled PCM stopped and emitted a receipt. Browser audio clock estimates playback, not sound at the listener's ears.
- Only fully rendered synthesis segments count as spoken text. A cut-off phrase has a time estimate, not guessed words. The full original answer remains in chat.

## Diagnosis
- The long-pause interpretation path dropped conversation history. Both interpretation paths now get the same two recent exchanges, bounded to 320 characters per message.
- Routing treated ordinary it/that/this follow-ups as unresolved without a research catalogue key. It now routes clear general follow-ups with history to the normal response writer, while true ambiguity still gets clarification.
- After a generic repeat invitation, discarded audio no longer mixes with a fresh topic. A focused clarification still retains the original request.
- Acoustic turn detection and final audio interpretation remain mostly sequential. These fixes did not shorten or parallelize those stages. Pocket's first PCM is generally a smaller contributor than endpointing and interpretation.

Replay from the repository root with PYTHONPATH=voice_agent/src:scripts .venv/bin/python scripts/dgx_voice_conversation_soak.py.
