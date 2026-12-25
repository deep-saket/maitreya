# ADR 0010: Play the published reply using DGX TTS

Use the browser's call opt-in to connect the existing response writer to a pinned Foundation `streaming_tts` deployment. Prefer Kyutai Pocket TTS. It receives the actual published reply text, not the microphone audio or private reasoning; do not use an audio-to-audio conversational model to generate a different answer. Chrome's local role is decoding and playing PCM. No synthesis model is loaded by Maitreya on the Mac.

A confirmed question or request that is still waiting for a reply may get a neutral “Sure.” only after the user has stopped and the short reply wait has elapsed. It is capped per turn and rate limited across turns. It cannot authorize a task, claim it ran, persist as a reply, or take precedence over the final answer. Draft fillers remain proposals.

A speech/resumption, invalidated revision, or hang-up stops current playback. If DGX synthesis or browser playback is unavailable, show the reply as text. Generated waveform frames are neither stored as call audio nor written to trace or Redis. An open microphone can still physically pick up room audio; use headphones when verifying interruptions.

Acceptance includes a real DGX-generated replay and an isolated browser playback/stop test, but not physical microphone echo/latency qualification or full duplex.
