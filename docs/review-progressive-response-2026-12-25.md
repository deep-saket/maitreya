# Progressive response delivery review

The requested response-layer implementation is present. Local tests and browser verification pass. Real Gemma/Pocket TTS qualification and latency measurement remain blocked by the disconnected DGX tunnel; they are not claimed complete.

## Delivered behavior

- Progressive calls are independent of recording consent. The Calls checkbox defaults on; raw microphone recording defaults off. The server validates flags, snapshots settings and reports effective processing. Enabled calls use two-second cadence, a one-second new-audio minimum and delta snapshots independently of whether audio is saved.
- Hearing extracts meaning and an optional heard fragment; it does not compose an answer. The stock proposal prompt migrates while preserving custom active prompts and rollback. Task/draft ownership is unchanged.
- Module 3 snapshots each completed chunk's current draft, conversation, real task status, verified result summaries and current read-only handoff. A separate bounded, exact-Foundation text call proposes a typed acknowledgment, short answer prefix, truthful progress update or silence. A general LoRA prefix is distinguished from source-verified research content. Source/action claims outside the available state are rejected.
- One background proposal is owned by the controller, superseded by newer chunks/revisions, and cancelled for final-inference priority. A completed candidate remains available during acoustic endpointing. Playback uses the existing quiet-gap priority queue and interruption fence. The empty research-progress callback no longer suppresses ordinary acknowledgments.
- The final writer receives only confirmed current-draft early playback as continuation context. Written answers stay complete. Spoken output removes only an exact leading opening confirmed fully rendered; unplayed, partial, different or correcting text remains. Receipts preserve the confirmed opening when an interrupted final suffix is projected into conversation history.
- Calls inspection shows Module 3 context, actual model input, candidate/basis, decision/reason, selection/discard, TTS and browser timing. Snapshot cancellation is visible without recording. Expiry, queue eviction and revision clearing are observable. Browser scheduling is recorded for interim speech as well as final replies; it does not prove physical audibility.

## Verification

The full backend suite passed 271 tests in the latest 16.02-second run. Fifteen frontend unit tests, the strict TypeScript/Vite build, and all 19 browser scenarios passed; the final browser run after source freeze took 28.6 seconds. Lint/format, OpenAPI drift, whitespace, credential leakage and changed-document links passed. Focused regressions reproduce the former empty-callback acknowledgment defect and cover hearing-to-response-to-quiet-playback without recording or durable tasks, resumed-speech suppression, stale/timeout/cancel paths, queue discard observations, provenance rejection and exact rendered-prefix continuation. Browser fixtures remain deterministic, not model-quality evidence.

An initial integration run caught a too-short interval rejected by Settings validation and incomplete speaker/engine test doubles. These were corrected without weakening validation. One existing exact-context assertion was updated for the extraction-only context, a dictionary-comprehension syntax error was corrected before activation, and generated contracts were refreshed. The browser fixture's origin-set mutation was restored after ngrok support had made the set immutable. Final local checks replace those earlier failures.

## Real-model blocker and next gate

The normal studio had zero active calls and healthy Redis before reload. The Foundation loopback listener disappeared. The user's authenticated SSH control socket no longer exists; direct SSH to <DGX LAN address> times out, and the known DGX local hostname did not resolve. A fresh exact-deployment prompt probe therefore stopped at gateway discovery and ran no new inference. A reconnect request was sent while local verification continued. No substitute provider, local model or worker change was made.

The reviewed studio was reloaded with the hearing stock prompt v4 and Module 3 early response prompt v1. Typed per-call/candidate/context contracts are served. Redis returned healthy after a transient startup recovery warning; the authenticated public ngrok health check returned 200. UI availability remains separate from model availability, and new microphone calls are correctly blocked while DGX discovery is unavailable.

A separate Chromium check of the actual authenticated public studio returned 200 with zero page errors. Progressive replies were checked, microphone recording was unchecked, and Start talking was correctly disabled for the unavailable gateway. This checked the deployed UI, not the deterministic fixture server or microphone inference.

After restoring the existing DGX tunnel, run matched LoRA, long-request, research, correction, incomplete-reference and interruption cases in isolated storage. Verify actual candidate text, selected speech, final continuation and cancellation separately. Measure speech-end-to-first-acknowledgment, first-useful-content and final completion with repeated trials before publishing p50/p95 or claiming the five-to-six-second gap is resolved. The two-second proposal deadline is an implementation bound, not measured model latency. A natural microphone/speaker/echo check remains necessary.

See [ADR0013](adr/0013-response-owned-early-speech.md), [ownership](state-ownership.md) and the [implementation ledger](implementation-status.md). Changes remain local; no commit or push was requested.

## December 25 morning publication verification

The gateway tunnel was restored and the DGX gateway, studio runtime and Redis responded successfully. The current source passed 284 Python tests, 15 frontend unit tests, 19 browser tests, strict production build, lint, formatting and OpenAPI drift. Two isolated synthetic DGX replays used the configured Gemma E2B and Pocket TTS deployments with recording disabled. The correction case committed a response and browser playback completed; the first LoRA case aborted because audio processing fell behind. A separate isolated LoRA retry committed a text response, but misheard LoRA and reported speech playback unavailable. These are explicit remaining voice reliability gaps, not a successful latency benchmark. No physical microphone or speaker qualification was performed.
