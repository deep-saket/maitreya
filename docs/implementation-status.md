# Implementation ledger

This file is the required starting point for subsequent work. Update acceptance criteria and evidence with each substantial change. The full requirements are preserved in requirements.md. This is a functional initial implementation, not a claim that every section of the full studio specification is finished.

## Current review acceptance

The completion review must close these checks before handoff: source/contract consistency; bounded microphone and voice-session lifecycle; stale-result and duplicate-commit guards; loopback/origin and credential-redaction checks; Python tests; strict TypeScript build; frontend unit tests; browser integration tests; and separate real Foundation model checks. The reviewer must fix reproducible defects, record the final outcomes in [implementation-report.md](implementation-report.md), and keep unsupported or unqualified requirements visible below.

Documentation review acceptance: every current transport, schema, ownership rule and startup command must agree with source; test scenarios must identify exercised versus missing coverage; model failures must remain visible until replaced by a clearly dated rerun. Dependencies are the actual reviewed source and executed test evidence. The next verification step is a final source/documentation cross-check after code review fixes land.

## Milestone gates

| Gate | Status | Acceptance / evidence |
|---|---|---|
| G1 Shared core, contracts, persistence | Implemented | One Engine for CLI/API; real StateGraph; validated semantic state; atomic commitment/outbox; checkpoint privacy tests |
| G2 Functional research studio | Implemented, partial feature depth | All sixteen sections; actual backend data; graphs, inspectors, trace playback, state, settings, documentation; no fabricated benchmarks |
| G3 Foundation gateway integration | Implemented | Exact deployment discovery and calls; real Gemma text and synthetic-speech understanding, Silero VAD and LiveKit acoustic checks (4/4 passed); current gateway offline |
| G4 Microphone and continuous perception | Implemented, experimental | AudioWorklet capture; 16 kHz PCM; bounded ordered WebSocket ingress; VAD/pause/turn checks; revision invalidation; manual stop separate; simulated barge-in labeled |
| G5 Research-quality acceptance | In progress | Deterministic browser tests executed; broader real recorded-speech evaluation, latency/overhead characterization and long-run retention remain |
| G6 Task and text response slice | Implemented; live qualification blocked | Read-only plugin tasks, bounded conversation, prompt versioning, response epochs and Redis/in-process delivery; enterprise tools, full memory, TTS and reminders remain future |

No calendar deadline has been supplied. Work is sequenced by acceptance gates, with highest-priority correctness blockers first. Set a deadline and trim a milestone explicitly rather than claiming unverified completion.

## Evaluation slice under review

E01 acceptance for this change: a versioned synthetic-text dataset; exact-deployment runs through the shared Engine in fresh isolated sessions; actual per-case semantic/trajectory/reliability checks and measured latency; persisted results with trace links; JSON/CSV exports; and deterministic tests kept separate from real-model evaluation evidence. This introduces a native ATF-style runner because no external ATF implementation existed. It must never label lexical fixture checks as benchmark accuracy. Dependencies are the shared Engine, SQLite evaluations table and Foundation deployment selection. Next verification: focused API/runner tests, then an explicit real-gateway run when configured.

## Prioritized next work

| ID | Priority | Work / acceptance | Prerequisites / verification |
|---|---|---|---|
| V01 | P0 | Real speech fixtures covering long pauses, resumptions, corrections and multiple turns; prove no stale/duplicate commitment | Approved licensed WAV corpus; real Foundation tests distinct from mocks |
| V02 | P0 | Measure controller throughput and backlog on target gateway; tune window sizes without unbounded buffering | Live continuous speech; end-of-speech to commit p50/p95 and queue depth |
| V03 | P0 | Review finalization watermarks and broader speech-resumption races on the target runtime | Deterministic slow-worker cancellation and stale-guard tests exist; expand commitment-race and real-audio cases |
| T01 | P1 | Integrate typed context/model/event contracts throughout all boundaries, complete outbox/recursive mutation schemas and strengthen generated TS API integration | Pydantic classes and generated OpenAPI/TypeScript with drift checks exist; preserve schema compatibility and add contract-generation checks |
| O01 | P1 | Nested model/persistence spans, selected-edge labels and cross-trace comparisons | Recursive JSON-pointer diffs and invocation selection implemented; node traces and registry tests exist |
| O02 | P1 | Paged event delivery, explicit resync gap notices, trace retention and measured telemetry overhead | SQLite sequence exists; long-run reconnect tests |
| S01 | P1 | Async serialized storage worker and schema migrations | Preserve atomic commitment/outbox and close/invalidation guards |
| S02 | Completed slice | Idempotent outbox dispatcher and processed-event store implemented | Deterministic restart/redelivery tests; live Redis qualification remains I02 |
| E01 | P1 | Expand native fixture evaluator into labeled perception/understanding/trajectory/reliability benchmark suites | Native versioned synthetic text evaluator, actual latency, trace links and JSON/CSV exports implemented; never treat fixture checks as benchmark accuracy |
| A01 | P1 | Retention pruning and cleanup for explicitly approved evaluation audio | Bounded opt-in fixture store, original audio playback and new-execution replay are implemented and tested; ordinary audio stays unretained |
| U01 | P2 | Graph subgraph collapse, module filters and richer supported model probability plots | Source links, invocation chooser, failure/commit jumps and panel-width controls implemented; use actual registry/telemetry |
| U02 | P2 | Broader accessibility, alternate devices, browsers and production bundle tests | Existing focus/keyboard controls and desktop/mobile layout |
| SEC01 | P1 | Expand sensitive-field policy and export approvals for real private data | Current credential redaction is not general PII anonymization |
| FUT01 | P3 | Context Recorder / Builder / Storage | Define ownership and snapshots before implementing memory |
| FUT02 | P3 | Enterprise workflows and permissioned tool execution | Read-only task slice implemented; explicit permission boundaries before consequential actions |
| FUT03 | P3 | TTS and actual playback | Text dialogue and response epochs implemented; speech output remains future |
| FUT04 | P3 | Independent reminder worker and job persistence | Idempotent tasks, scheduler authority and recovery |

## Definition of done policy

A gate is complete only with working implementation, typed boundaries, ownership documentation and executed verification. A future feature may remain visible as planned; it must never appear available merely because a similarly named model is in the gateway registry. Revisit compatible P0/P1 items on the next turn and record new findings here.

## Historical initial-studio review evidence

At the initial 15 December review, 44 Python tests, 5 frontend unit tests and 9 browser scenarios passed; strict production build, lint/format and schema drift checks are recorded in implementation-report.md. Four explicit Foundation smoke checks passed. At final availability checking, the gateway/tunnel on port 18000 was no longer listening; restore it for new inference. Existing evidence remains historical.

## Streaming understanding → tasks → conversation milestone (implemented; service qualification blocked)

User request is preserved in `docs/requirements-streaming-tasks.md`. Acceptance for this change: preserve Module 1 and raw-audio policy; import the exact supplied catalogue immutably with validated references/version/hash; keep domain matching/handlers in an injected replaceable plugin; commit-only idempotent tasks and verified results through a real Module 2 graph; text-only Foundation response generation with bounded context, grounded fallback and epoch cancellation; versioned editable/testable/rollback prompts; explicit Redis transport health, outbox recovery and allowlisted inspection; six additional functional studio pages; generated contracts, deterministic regressions and separate available real-model checks. Dependencies are the current Engine/store, Foundation gateway, supplied catalogue and optional local Redis. Next checks: plugin/core tests, prompt/version isolation, duplicate/restart tests, Redis outage/recovery tests, frontend build/browser scenarios, then actual endpoint diagnostics. No calendar deadline was supplied.

Work ownership: generic Module 2/3 contains no demo imports; bootstrap injects the research plugin. Catalogue answers are data, not executable instructions or independently verified research. Native partial text/audio decoding remains disabled when unsupported; complete responses must not be presented as token streaming. Redis outages preserve SQLite authoritative records and pending outbox events; no silent transport substitution is permitted.

Final review slice: acceptance includes cancelling in-flight provisional candidate updates after invalidation and preventing delayed outbox requests from acquiring a fresh publication epoch. Dependencies are persisted response epochs and current voice callbacks. Next verification is deterministic cancellation/delayed-delivery regression tests, followed by the complete checks and contract regeneration.

## 17 December 2026 handoff

Implementation, integration and review fixes are complete for the deterministic milestone slice. The normal application starts at http://127.0.0.1:8000 and loads the exact 22-entry/11-source seed, eight prompt profiles and the actual 18-node/19-edge task graph. Final results: 60 Python tests, 8 frontend unit tests, 11 browser scenarios; strict build, Ruff/Prettier and OpenAPI drift checks pass. The 61-case deterministic catalogue evaluation passes; this is not generalized semantic/model accuracy. See [current report](implementation-report-streaming-tasks.md), [diagnostics](streaming-runtime-diagnostics.json) and [matching evidence](matching-evaluation.json).

Review fixes include serialized catalogue access, correct capability/UI contracts, actual context rendering, pinned prompt versions, bounded provisional snapshot cancellation/reset, generation tokens preventing cancelled candidates from returning, input-pinned response epochs preventing delayed outbox publication, browser delivery acknowledgment, and a shared SQL transaction lock. Recovery includes durable processed-event identities, result uniqueness, explicit in-process transport, Redis restart reconciliation and bounded retry. No push was made.

| ID | Priority / status | Acceptance still open | Blocker / next verification |
|---|---|---|---|
| I01 | P0, runtime blocked | Run new Module 1 → tasks → Gemma text path against exact available deployments; verify conversation, grounded results, correction, cancellation and partial snapshots | Foundation gateway at 127.0.0.1:18000 unavailable. Restore existing gateway/tunnel; run real smoke and milestone scenarios. Historical four-check evidence is separate. |
| I02 | P0, runtime blocked | Qualify live Redis outage/restart, pending reclaim and worker recovery with actual server | No Redis listener; Docker daemon unavailable. Start authorized Redis/Compose and repeat recovery scenarios; fakeredis checks already pass. |
| I03 | P1, unqualified | Measure target-runtime audio-to-commit/response p50/p95, engagement rates, sustained queue depth and resource bounds | Real gateway/audio corpus required. Only deterministic catalogue matching latency is recorded. |
| I04 | P1, evaluation depth | Labeled broader matching, ambiguity, response factuality and multi-plugin replacement evaluation | Current canonical/alias fixtures are finite sanity checks. No semantic disambiguation LLM or generalized research QA is claimed. |

The complete live acceptance gate remains open for I01/I02. This follows the request's explicit endpoint-unavailable provision: deterministic infrastructure is delivered and service blockers are identified. Continuous perception, optional snapshots and engagement remain experimental; full personal memory/enterprise actions/TTS are explicitly outside this milestone.

## Voice playground clarity and connection review (active)

User acceptance: one primary microphone conversation flow, live event visibility on the same page, developer/manual controls collapsed, no travel fixture selection in the normal flow, and explicit connection/role/coordination blockers instead of unexplained disabled buttons. Discover and pin compatible Foundation roles without arbitrary replacement or fabricated models. Distinguish gateway reachable, registry ready and actual successful inference. Preserve manual/model testing behind explicit developer controls. Dependencies are the Foundation registry, existing voice controller, telemetry and Settings; no worker setup or access change is authorized. Next verification: current live diagnostics, deterministic readiness/error-path tests, strict build and browser tests for connected and disconnected UX; run real inference only if the configured gateway is reachable.

## Minimal voice draft proposals (active)

Acceptance: one optional audio-snapshot model call proposes add/revise/drop/no change and an optional acknowledgment. It sees cumulative audio, one bounded previous draft, and enabled capability IDs. The task coordinator owns an ephemeral per-turn draft with stable identity and rejects stale results. No snapshot may create a durable task or publish a reply. Full audio still owns final commitment. Dependencies: existing VoiceController, Foundation call, candidate graph, and live trace. Verify lifecycle, model contract, correction/no duplicate, and the live gateway separately.

### Minimal voice proposal verification, December 18

One optional cumulative audio snapshot produces one advisory model proposal: add, revise, drop or no change, plus an optional acknowledgment that is not delivered. The model sees the last accepted objective and enabled capability IDs; the coordinator owns one ephemeral draft, its identity, revision and audio boundary. No draft writes tasks or mutates previously committed tasks. Full audio still drives authoritative commitment. The Live Activity event records before/after draft state and the applied change.

Verified: 73 backend tests, 12 frontend unit tests, 13 fixture browser tests, strict frontend build, Ruff and OpenAPI contract check. A controlled synthetic-audio replay with live DGX Gemma proposed add then revise on the same draft, with zero prior tasks and one final moshi.duplex Q&A task after commitment, at an isolated 700-token final budget. This does not qualify fully automatic acoustic correction or grounded Gemma output. The updated Mac studio is running with Redis and gateway registry access; the production snapshot flag remains off and output budget remains 1,500. Remaining: live mic-to-answer at production defaults, multiple simultaneous drafts, edits to committed tasks, native incremental inference, and full acceptance coverage.

### Turn detector disconnect recovery

The reported live turn ended before semantic inference: the selected acoustic worker closed with 1011 after the 20.75 s endpointing request. No turn, task, or response was committed; the original audio was not retained. Both registered detectors later accepted synthetic clips at the same duration, so the underlying worker failure was not reproduced. The voice controller now records the exact detector ID for endpoint checks. On a 1011 it discards the incomplete turn, tells the user to repeat it and keeps the microphone open. It never resends the failed clip, substitutes a detector, or commits based on the error. Regression: injected failure produces no inference or commit, and a new independent turn succeeds. 74 backend tests, 12 frontend unit tests, OpenAPI drift check and strict build passed. This is separate from Gemma's existing context-budget blocker.

### Hybrid automatic endpointing

Each speech revision gets one normal acoustic check after the configured short pause. If the detector holds, the controller waits for a longer silence (3 seconds at default settings), then submits the frozen clip for one bounded complete-or-incomplete Gemma decision. It does not repeatedly send increasingly silent versions to the acoustic detector. Silence alone cannot commit: a valid explicit completion with a nonempty objective and the existing audio-revision barrier are required. Unknown, incomplete, rejected or failed confirmation leaves the system listening and creates no task. Resumed speech invalidates the check. Long trailing silence is bounded in the buffered audio; no manual button or threshold/default-detector change was introduced.

Synthetic matched-clip probe, 3 utterances × 2 pauses per detector: LiveKit passed the intended complete and corrected clips at threshold 0.70 but also accepted the explicitly unfinished phrase; Easy Turn held that unfinished phrase and held the complete question, passing the corrected question. These are spot checks, not a model ranking. The compact Gemma fallback accepted the complete question, held the unfinished phrase, and conservatively held the corrected clip. Tests: 78 backend, 12 frontend, 13 fixture browser, contract drift, lint and production build. The live DGX worker still reports 4,096 unless the operator applies the staged 8,192 change; this patch does not alter that setting. Broader speech and reply qualification remain open.

### Hybrid endpointing: detector failure fallback

Acceptance: a confident acoustic completion takes the fast path; an uncertain result, detector disconnect or timeout preserves the current clip and permits one semantic check after the longer pause. Resumed speech invalidates either path. No button, silent acoustic model switch, repeat submission to the detector or task based on silence alone. Dependencies: existing VAD, voice controller, and pinned Foundation understanding model. Verification: injected acoustic failures through the continuous controller, revision tests and the studio build.

Verified on Mac: 83 backend tests, 12 frontend unit tests, 13 fixture browser tests, strict build, formatting and OpenAPI drift checks. Controlled replay with real DGX Silero and Gemma plus an injected acoustic 1011 committed one complete question, held one unfinished phrase, and made one semantic check per clip. This proves the recovery path, not the cause of the original LiveKit failure or accuracy across arbitrary speech.

### Conversation repair and model comparison
Acceptance: a published same-session reply becomes ordered chat history; the latest general request is plain text for both voice and typed input. Do not reuse failed responses as conversational history. Grounded routes keep qualified evidence. The observed spoken Moshi fact paraphrase must route to question retrieval, while an explicit paper lookup returns readable source information. Test cancellation and no duplicate action, then compare exact DGX E2B output before and after with any separately available E4B variant. No silent production model switch.

Correction applied on Mac: chat-role history and a plain latest request for general replies, rule-based distinction between verified fact and paper retrieval, readable paper output, and a ten-second discovery cache for exact VAD selection with actual route validation on every window. Full backend 87 passed; prior browser fixture suite 13/13, frontend 12/12, OpenAPI/lint passed; catalogue evaluation 61/61. Real DGX E2B two-turn replay returned both Moshi measurements and resolved the follow-up. Voice understanding still needs a separate reliability and latency gate. See `voice-conversation-audit-2026-12-18.md`.

### DGX-only closure checks
The Mac hosts browser UI/coordination and test drivers only. Acceptance for the bounded-turn repair: reject any non-final output before SQLite commitment; allow silence after a full buffer without discarding it; discard an overlong spoken utterance and its tail without closing the microphone; rearm on VAD-confirmed quiet; clarify the latest request rather than recycling a previous topic. Verify deterministic regressions and live DGX-only audio separately. The existing full/partial audio paths remain explicit and no additional inference is enabled on the Mac.

DGX-only tested release activated. Verified resumed and corrected speech, room-tone hold/no task, two questions/two tasks, unsupported/clarification with the second DGX synthetic voice, and actual disposable Redis restart/reclaim without duplicates. Full suite: 99 backend, 12 frontend, 13 browser fixtures, 61 catalogue fixtures, lint/schema/strict build. Mac E4B and other known model listeners are off; Mac UI/Redis and idle-sleep inhibition remain. See [the 47-section acceptance report](requirements-closure-2026-12-18.md). Remaining gates: DGX E4B comparison after staged build and checksum copy, plus broader natural-microphone/latency qualification. Text replies are implemented; future speech playback and native incremental sessions are not claimed.

## User change review and publication (active, December 18)

Acceptance: preserve the user's current DGX-only/hybrid endpointing/draft/chat fixes, review ownership and failure paths, resolve concrete defects, execute the entire backend/frontend/browser/contracts/lint suite, rerun live gateway tests where access permits, scan the publication set for credentials and unintended data, reconcile Git history without force, and push the reviewed code as requested. Dependencies: current workspace and remote history, configured Foundation/Redis and existing DGX access. Next verification: independent voice/task/UI review, fresh deterministic tests and current gateway diagnostics; historical reports do not replace reruns. User now explicitly authorizes push and existing DGX testing.

### Reviewed publication verification, December 18

User source/design preserved. Fixed manual/automatic capture ownership, malformed VAD/zero-rate WAV validation, shutdown versus epoch cancellation, bounded unexpected-consumer retry and Redis reclaim scan progress. Fresh checks: 121 backend, 12 frontend and 14 fixture browser tests, strict build, lint/format and OpenAPI drift pass. A real disposable Redis 7.4.12 restart/reclaim run recovered two offline events with no duplicates and current projections. Credentials/runtime stores are excluded from publication. See [release review](review-release-2026-12-18.md).

The current Mac app/Redis are available with no active calls. This review could not rerun DGX inference: the configured gateway tunnel is absent and the supplied host rejected noninteractive SSH authentication. Prior user-run DGX evidence remains historical; no silent local/cloud fallback or worker operation was performed. Publication is authorized by the user, with both initial Git histories preserved and no force-push.
