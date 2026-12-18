# Required scenario traceability

This matrix maps the 30 scenarios in requirements §55 to the current test sources. “Deterministic” means software fixtures, not real model accuracy. Browser tests start a dedicated temporary-database fixture server; the normal application does not import it. Consult [implementation-report.md](implementation-report.md) for the last executed outcomes.

Sources: [backend API tests](../voice_agent/tests/test_api.py), [core tests](../voice_agent/tests/test_core.py), [voice tests](../voice_agent/tests/test_voice.py), [browser scenarios](../voice_agent/frontend/e2e/studio.spec.ts), [frontend ordering tests](../voice_agent/frontend/src/store.test.ts), [PCM encoding test](../voice_agent/frontend/src/audio.test.ts), and the explicitly invoked [real gateway smoke harness](../scripts/smoke_gateway.py).

| # | Required scenario | Current evidence / remaining coverage |
|---|---|---|
| 1 | Overview with actual model capability status | Browser fixture overview + real runtime inventory observed; registry readiness remains distinct from verified inference |
| 2 | System → Module 1 navigation | Browser architecture scenario |
| 3 | Component documentation inspection | Browser selects validation node and opens repository documentation |
| 4 | Actual LangGraph graph | Browser graph scenario + core compiled-graph/registry reference test |
| 5 | Typed input | Browser submit + API execution tests |
| 6 | Committed semantic understanding | Browser submit + core validation/commit tests; separate real Gemma text smoke |
| 7 | Corresponding execution trace | Browser submit → View trace |
| 8 | Node inputs/outputs | Trace payloads asserted at backend; browser exercises event inspector; detailed per-field browser assertions remain limited |
| 9 | State before/after | Browser inspector presence + core event snapshots |
| 10 | Actual state mutations | Core diff assertions + browser state-change inspector |
| 11 | Model execution spans | Inference node events are recorded; nested model/persistence span hierarchy remains incomplete |
| 12 | Historical trace playback | Browser recorded playback and API replay distinction |
| 13 | Retained audio fixture as new execution | Browser approved fixture retention/playback/new execution + API opt-in/replay tests; ordinary audio still has no misleading replay |
| 14 | Microphone permission failure | Browser rejects getUserMedia and verifies visible failure |
| 15 | Start/stop continuous voice mode | Browser with synthetic microphone + dedicated backend controller tests |
| 16 | Multiple turns in one call | Browser synthetic-microphone scenario + deterministic two-turn controller test; target-runtime real-speech qualification open |
| 17 | Simulated playback / barge-in | Browser enables explicitly labeled simulation; core asserts SIMULATED_BARGE_IN event; actual playback interruption is outside scope |
| 18 | Telemetry reconnect | Backend resume/cursor-reset tests and frontend reset/deduplication tests; wider forced-network failure coverage remains open |
| 19 | Duplicate/stale frontend updates | Frontend ordering tests |
| 20 | Empty/fixture context switch | Browser settings + core fixture-context assertion and version-conflict test |
| 21 | Silero independently | Real gateway silence protocol check observed during initial build; current synthetic-speech smoke must separately report outcome |
| 22 | LiveKit independently | Real gateway silence protocol check observed during initial build; endpoint quality is not established by silence |
| 23 | Gemma independently | Real text smoke success; explicit rerun passed generated-speech understanding with strict validation; evidence in model-smoke-results.json |
| 24 | Model playground cannot mutate live state | API isolated understanding test compares committed record count before/after |
| 25 | Persistent committed records | API state inspection + core committed-turn/outbox tests |
| 26 | Documentation opened from graph | Browser architecture/documentation scenario |
| 27 | Future modules marked unavailable/planned | Registry reference/status data reviewed; dedicated browser status assertion remains open |
| 28 | Approved trace export | JSON export route exists and redaction unit test passes; dedicated browser download/content check and approval policy remain open |
| 29 | Raw audio not retained | Core checks checkpoints/traces; API checks unavailable replay/state; controller asserts audio_retained false |
| 30 | Unsupported playback controls disabled | Browser checks Assistant speech unavailable is disabled |

The matrix is not a declaration that every full requirement is done. Advanced inspection, benchmark evaluation and wider real-audio coverage are tracked in [implementation-status.md](implementation-status.md). Add assertions for newly fixed defects rather than converting untested behavior into a pass label.

## Task and conversation milestone

Executed on 17 December: 60 backend tests, 8 frontend unit tests and 11 browser scenarios. [test_agent_milestone.py](../voice_agent/tests/test_agent_milestone.py) covers supported/paraphrased retrieval, two objectives, follow-up context, general/unsupported/missing routes, plugin disablement, duplicate events, immutable prompts/catalogues, prompt pinning/rendering, stale response epochs, delayed outbox cancellation, provisional invalidation races, worker recreation, session isolation, Redis reconciliation with fakeredis and SQL transaction isolation. API tests add prompt draft/preview/activation isolation and arbitrary Redis/SQL/audio-table rejection. Browser tests exercise catalogue/matching, immutable prompt editing, task/result/text publication and the new inspectors alongside the original microphone/replay tests.

Matching evaluation executes all supplied canonical questions/aliases plus four negative queries: 61/61 finite deterministic fixtures, measured p50 0.207 ms and p95 0.426 ms in [matching-evaluation.json](matching-evaluation.json). These are local matching timings, not audio/model/response performance or generalized accuracy.

Live Gemma response generation, actual Redis process restart, real incomplete-pause engagement and target-runtime end-to-end latency remain unverified because services are unavailable. The browser uses an explicitly labeled deterministic model fixture and temporary database. No fixture output is represented as current Foundation evidence.
