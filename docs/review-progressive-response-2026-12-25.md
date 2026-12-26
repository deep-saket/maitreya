# Progressive response delivery review

Updated 26 December 2026 UTC. All five requested software paths are implemented and covered locally. Real DGX/browser diagnostics confirm early proposals, interruption and exact-prefix continuation, but also expose interpretation errors and timeouts. The original five-to-six-second response gap is not qualified as resolved.

## Five requested points

| Point | Delivered and verified | Open acceptance |
|---|---|---|
| 1. Progressive processing independent of recording | Calls default progression on and recording off; typed per-call options, metadata-only backend/browser cases and actual unretained DGX calls | Natural microphone qualification |
| 2. Response-owned early speech proposals | Module 3 snapshots chunk meaning, conversation, tasks/results and handoff; pinned Gemma proposes neutral acknowledgments, useful openings or silence. Actual useful LoRA definitions were generated | Early calls sometimes exceed the two-second budget; incorrect partial meaning can still produce an irrelevant opening |
| 3. Prepare during speech, play during quiet, interrupt stale speech | Compatible chunks retain ready/playing speech. Meaning/revision changes and bounded eviction stop its buffer. Real new speech interrupted a prefix after 798 ms of browser rendering | Replacement-topic interpretation remains inaccurate in the live case |
| 4. Coherent final continuation | A pending final reply preserves its prefix until text publication. Only a fully rendered exact opening is omitted from final speech; full written answer remains. The DGX interruption case demonstrated that continuation | General model response accuracy and natural speaker/echo behavior |
| 5. Inspect each chunk and measure decisions | Actual context/model messages, candidates, reasons, selection/discard, TTS and browser receipts are inspectable. Read-only timing report separates acknowledgment, useful prefix and final completion, preserving missing samples | Matched repeated trials and physical mic/speaker timing; no p50/p95 claim from these small runs |

## Reviewed fixes

Hearing stays extraction-only. Module 3 owns speech content; the existing controller owns the background task, quiet-gap queue and revision fences; the speaker owns synthesis and browser receipts. No candidate creates a durable turn/task or changes atomic commit/outbox ownership. The legacy hearing acknowledgment field remains compatible, and stock hearing prompt migration preserves custom versions and rollback.

The follow-up fixes compatible chunks cutting useful speech, withdrawal losing older playback IDs, and bounded provenance eviction losing cancellation. It makes response eligibility and actual model messages explicit, rejects unresolved placeholders, and asks once for repetition after an invalid final schema. Failed snapshots require fresh speech before another attempt; trailing silence cannot silently retry the same clip. Successful delta advancement remains separate from that attempt cursor.

Final commitment no longer cuts an early opening merely because final text is still generating. Publication preempts it immediately. Interim synthesis must start within 1.6 seconds, then has a separate 12-second stream budget; the former first-frame bound no longer chops an already-started stream. Resumption and close cancel the deferred final watcher. Only exact, fully browser-rendered phrases can suppress repeated spoken content.

Raw microphone retention remains default-off. Diagnostic probes use temporary isolated storage, synthetic Foundation-generated speech and the actual browser `AssistantPlayback` implementation. They remove input PCM after each run. The normal studio's settings and saved calls are not experiment fixtures.

## Final local verification

| Command | Result |
|---|---|
| `PYTHONPATH=voice_agent/src .venv/bin/pytest voice_agent/tests -q` | 296 passed in 19.74 s |
| `npm test --prefix voice_agent/frontend` | 15 passed |
| `npm run build --prefix voice_agent/frontend` | Strict TypeScript and production Vite build passed |
| `npm run test:e2e --prefix voice_agent/frontend` | 19 passed in 35.0 s |
| `make lint` | Ruff lint/format and frontend Prettier passed |
| `PYTHONPATH=voice_agent/src .venv/bin/python scripts/check_contracts.py` | OpenAPI matches the app |
| `node --check scripts/probe_early_browser.mjs` | Passed |
| Whitespace, changed-document links, credential/audio evidence scans | Passed |

New regressions cover compatible/withdrawn chunk scope, 17-chunk eviction, silence-only retry suppression, schema-error repair with zero commitment/outbox, pending final handoff, resumption cancellation, slow first frame versus a valid continuing stream, and placeholder rejection. Existing suites cover default-off audio retention, stale/duplicate commitment, ordering, origin restrictions and playback-aware continuation. Browser fixtures are software evidence, not model accuracy benchmarks.

Earlier test setup failures included invalid too-short Settings values and incomplete doubles; these were corrected without loosening validation. An exact-context assertion and a pre-activation syntax error were also fixed. Final successful runs supersede those local failures. Real-model failures below remain recorded.

## Real DGX evidence

All inference used the configured Foundation public gateway with runtime-discovered exact deployments: Gemma E2B for hearing/text, Silero for VAD, LiveKit for turn completion and Pocket TTS for synthetic input/output. No worker URL, local substitute or alternate provider was used. Readiness is distinct from successful inference.

The [earlier diagnostic](experiments/progressive-response-dgx-diagnostic-2026-12-25.json) is non-passing. Synthetic “LoRA is” was heard as “Loraeis.” A long request produced a useful opening that a compatible chunk cut after approximately 30 ms, then final semantic metadata validation failed. These observations drove the playback and repair fixes. The probe's short fixture now says “low rank adaptation”; the acronym failure is preserved.

A subsequent six-case run exposed a research-input backlog abort, incorrect partial objective, schema failure and correction retaining both topics. Its old ten-second browser stopping rule also ended some cases before their final result. The runner now waits for a completed clarification or its explicit 24/35-second bounds and reports missing call data rather than crashing. Those changes do not turn earlier failures into successes.

The [post-handoff three-case diagnostic](experiments/progressive-response-dgx-diagnostic-2026-12-26.json) contains actual proposals, receipts, continuation and failure timings:

- Full-name LoRA: one committed reply completed browser rendering. Early response and acoustic checks timed out; first final PCM arrived 15,748 ms after the observed pause. This fails the responsiveness goal.
- Unfinished comparison: zero committed turns, then one completed clarification. Early response/acoustic timeouts remain visible.
- Interruption: useful prefix interrupted by new speech; another prefix fully rendered; final spoken output omitted that confirmed exact opening and completed. The final answer incorrectly retained the original topic alongside quantization. Useful prefix PCM for the resumed revision arrived 1,537 ms after its observed pause; final PCM arrived after 7,893 ms. These are individual diagnostic timings, not distributions.

The report precedes the final fresh-speech attempt-cursor and bounded-provenance fixes; those have deterministic verification only. Observed pause is a controller event, not measured acoustic speech end. Browser receipts do not establish physical audibility. No controlled before/after latency improvement, natural microphone/echo qualification or representative p50/p95 is claimed.

## Remaining gate and publication

P0 acceptance remains a matched repeated six-case real-model run with correct topic replacement, bounded input processing, useful speech within the target timing, no stale playback and coherent final continuation. Use stable DGX capacity and collect at least 20 valid observations per reported distribution; qualify natural microphone/speaker/echo separately. Do not loosen schema/provenance checks to hide model failures.

The user authorized commit and push after review. This follow-up preserves the existing `a0de23f` implementation commit and Git history. See [ADR0013](adr/0013-response-owned-early-speech.md), [ownership](state-ownership.md), [timing report usage](experiments/voice-latency-reporting.md) and the [implementation ledger](implementation-status.md).

The final backend was gracefully reloaded with zero active voice sessions/tasks. Local health reports Redis connected with no error; authenticated Foundation inventory reports 21 registered models. The active authenticated ngrok studio health returns 200. A stale saved public access record initially returned 404/401; it was synchronized to the existing active policy without credential rotation or tunnel changes. Generated screenshot churn and local IDE files are excluded from publication.
