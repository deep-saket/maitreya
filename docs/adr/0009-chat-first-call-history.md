# ADR 0009: Private call archive with a turn-first viewer

## Decision
Keep the normal entry point chat-first, with a new session per microphone call and a visibly disclosed, explicit per-call archive flag. Archive only the user input, as bounded mono PCM16 stored locally after hang-up; keep it out of model checkpoints and Redis. Call playback does not imply a speech-generation capability.

Group speech, pause, draft proposals, handoffs, and final attempts from actual trace events. Use the stable controller draft identifier between a speech start and its final attempt, and distinguish provisional draft operations from commits. Keep raw developer diagnostics behind an expandable panel.

Calls deleted by ID, date range, or all calls are removed with their app-owned audio, traces, tasks, responses, projections, and checkpoints. Active calls are protected and deletion refuses to misreport success on related storage failure. This is application-level deletion, not deletion from independent operating-system backups.

Prefer ready Silero VAD v6 and LiveKit Turn Detector v1.1-mini by registry identity when the caller did not select a detector. Preserve explicit overrides and avoid arbitrary selection among alternatives.

## Verification
Isolated backend tests exercised WebSocket PCM capture, two calls, two numbered turns, byte-range WAV, range/all deletion, and non-retaining clients. A real DGX synthetic correction run committed only Moshi, archived playable RIFF audio, and exposed a real partial proposal, two pauses, a resume and final task/reply. This does not qualify physical microphone capture or assistant speech.
