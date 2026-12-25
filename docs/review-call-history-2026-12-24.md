# Call history and progressive voice review

Reviewed 2026-12-24, Asia/Kolkata. The user's call/chat UI, exact listener clips, preliminary read-only lookups, bounded final interpretation, speech synthesis and playback changes are preserved. This is a local review/update; no commit or push was requested for this slice.

## Fixes

- Raw microphone audio is now default-off. A separate per-call checkbox explicitly opts into playback recordings and exact listener clips. Metadata-only calls retain their text/events, status and exact received duration with NULL PCM; they do not acquire listener clips or force snapshot inference.
- Response cancellation and interruption bypass the delivery worker's long-lived lock. Session checks and epoch invalidation complete without waiting for model inference; closed/deleted sessions remain rejected. Provisional graph updates retain deletion coordination.
- Reuse of preliminary results now requires the exact committed call draft ID, as well as revision, registry/capability version and pinned inputs. A delayed request cannot consume a newer draft's result merely because other fields match.
- An explicit audio clarification with no objectives reaches the clarification path instead of being treated as an unfinished task.
- Successful call deletion clears cached call/trace and derived inspector content, while preserving unrelated server records. Purge regressions cover both existing and absent Redis consumer groups. Deletion is scoped to closed saved calls.
- Public capability/architecture status now reflects optional Foundation synthesis/browser playback. Generated OpenAPI/TypeScript contracts were refreshed and formatting normalized. Existing typed/replay browser assertions were adapted to the chat-first layout and multiple retained sessions.

## Executed verification

| Check | Result |
|---|---|
| Full Python suite | 204 passed, 15.12 seconds |
| Frontend unit tests | 15 passed across 6 files |
| Browser suite | 18 passed; confirmed by Playwright last-run status with no failed tests |
| Strict TypeScript / Vite build | Passed |
| Ruff / Prettier | Passed after correcting one import order issue |
| OpenAPI drift check | Passed; generated contracts refreshed |
| Default recording privacy | API and browser tests confirm metadata/turns persist, audio endpoint returns 404, PCM stays NULL and no listener clips exist |
| Recording/deletion | Explicit recordings, exact clips, independent inspector scrolling, call/date/all deletion and unrelated-session preservation verified with isolated fixtures |
| Cancellation | Busy-delivery-lock regressions reproduce the previous delay and now return promptly |
| Final hygiene | Git whitespace check, configured-secret leakage scan and changed-document relative links passed |
| Reloaded studio | Healthy on localhost:8000 in persistent tmux; Redis connected, Foundation connected, voice/text readiness enabled, zero active calls |

Browser tests use deterministic models, fake microphone input and temporary storage. Synthetic playback tests exercise WebAudio scheduling/stopping; they do not establish physical speaker audibility or acoustic echo performance. One initial browser assertion expected a removed intent heading; a second selected an ambiguous replay button. Both were corrected to inspect the actual typed result and enabled retained-text action. Final browser status is passing.

## Current DGX evidence

Authenticated SSH verified DGX Spark at <DGX LAN address>. The existing Foundation gateway on DGX loopback port 18000 was healthy. The Mac loopback port 18000 forward was restored through the user's authenticated SSH master; no worker, deployment, credential or SSH trust policy was changed. Runtime discovery resolved exact Gemma E2B, Silero, LiveKit and Pocket TTS deployments.

The isolated two-turn delta replay sent only generated synthetic speech. The Moshi latency question committed one grounded task, returned 160 ms theoretical/about 200 ms measured with source qualifications, and produced reply PCM. It observed first reply PCM 7.382 s after synthetic input ended. The ordinal follow-up had no durable response/committed objective in the measured replay, despite speech output; its expected reference check failed. This limitation remains open and is not hidden by the passing fixture tests. These are two observations, not latency distributions or a quality benchmark. See [actual replay rows](experiments/review-dgx-2026-12-24.json).

Broader natural-microphone/noise/echo, aggregate archive quotas/retention and spoken follow-up reliability remain unqualified. Worker-side cancellation and native incremental decoding are not claimed. Recorded input is opt-in; synthesized output remains transient.

## Ownership and operation

SQLite owns metadata, approved input recordings/clips, committed understanding, tasks/results and responses. VoiceHandoff owns bounded ephemeral read-only results; the exact draft identity is included in committed provenance. VoiceSpeaker owns transient synthesis/playback IDs; UI publication remains distinct from measured browser playback. Browser caches lose deleted content after successful scoped deletion.

The local app should be reloaded only when no voice call is active. The Foundation tunnel depends on the authenticated SSH master remaining available. Use [project rules](../AGENTS.md), [API contracts](api-reference.md), [state ownership](state-ownership.md) and [development guide](development-guide.md) for extensions.
