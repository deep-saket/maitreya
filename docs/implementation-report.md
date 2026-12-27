# Implementation and review report

Historical initial-studio report. Current behavior is described in the [17 December task/conversation report](implementation-report-streaming-tasks.md).

Latest follow-up, 27 December: [chunk conversation memory](chunk-response-memory.md) now reaches provisional hearing as well as early/final response composition. Verification: 307 backend, 15 frontend and 19 browser tests, strict build, lint/format and contracts pass. Live validation stopped at Foundation discovery. The [26 December five-point review](review-progressive-response-2026-12-25.md) preserves the earlier DGX diagnostics and open quality/latency gate. The initial counts and availability below are historical.

15 December 2026, Asia/Kolkata. Maitreya started as an empty repository. It now has a functional local development studio and one shared Python perception pipeline. The original extended specification is preserved in [requirements.md](requirements.md).

## Delivered

All ten studio sections are connected to the backend: overview/diagnostics, agent playground, hierarchical architecture explorer, execution debugger, state explorer, isolated model playground, sessions/replay, evaluation, repository documentation and validated settings.

The shared LangGraph pipeline snapshots context, calls an exact discovered Foundation deployment, validates semantic output, and atomically commits a unique turn with an outbox entry. CLI, HTTP and voice sessions use that same Engine. Invalid or stale output cannot commit. Typed text bypasses acoustic stages; the trace records that bypass.

AudioWorklet captures device-rate audio and explicitly converts it to bounded 16 kHz mono PCM16. Manual recording/upload and experimental continuous perception are supported. Continuous calls use VAD, pause candidates and acoustic turn checks outside LangGraph, preserve ordered frames, continue across accepted turns, and invalidate pending work on speech resumption. The finalization barrier waits for VAD to classify the received-audio watermark before commitment. Simulated playback/barge-in is labeled; assistant dialogue and speech remain unavailable.

The debugger uses the compiled graph, real events, stable invocation spans, checkpoint history, before/after snapshots and recursive JSON-pointer mutation highlights. It supports recorded playback, filtering, invocation selection, failure/commit jumps, panel-width controls and redacted exports. Architecture components link to allowlisted source and repository documentation.

Ordinary audio is never persisted or checkpointed. A separate bounded evaluation-fixture store requires explicit approval before retaining audio, and enables original-input playback and new executions. Re-run always creates new request/trace identities. Empty and controlled fixture contexts are isolated; model-playground context selection does not alter live settings.

A native ATF-style runner executes a versioned three-case synthetic text suite in fresh sessions through the same Engine. Results include explicit expected/observed checks, trace links, measured latency and JSON/CSV export. Lexical fixture checks are labeled as sanity checks, not benchmark accuracy. Perception benchmarks remain empty until real labeled evaluation is implemented.

## Review fixes

- Closed microphone permission/cancellation races and late-stream leaks; muted calls preserve their PCM timeline.
- Prevented false recording success when backend processing fails, and isolated playground settings from live configuration.
- Prevented automatic semantic retries after failed turns and stale tasks clearing newer audio.
- Added the analyzed-audio watermark barrier and persisted actual turn revisions.
- Enforced exact deployment response identity and audio capability/modality compatibility.
- Redacted credentials and audio before durable checkpoints; invalid model errors no longer expose raw content or private reasoning.
- Fixed partial configuration updates, websocket shutdown handling, authoritative telemetry reset, chunked request bounds and unknown session handling.
- Generated frontend API contracts from the real OpenAPI schema and added drift checking.

## Executed verification

| Check | Result |
|---|---|
| Python deterministic suite | 44 passed |
| Frontend unit tests | 5 passed |
| Playwright browser integration | 9 passed; final screenshot rerun recorded with the same suite |
| Strict TypeScript + production Vite build | Passed |
| Ruff lint/format and Prettier checks | Passed in final verification |
| OpenAPI/TypeScript generation | Exported from actual API; drift check included |
| Dependency audit | Zero reported npm vulnerabilities at the last installation |
| Foundation model smoke checks | 4 of 4 passed; see evidence below |

Tests include atomic commitment/outbox behavior, rejection/cancellation and resumption races, exact model selection, raw-audio/checkpoint privacy, configuration isolation/conflicts, fixture opt-in/replay, checkpoint inspection, body/origin restrictions and telemetry ordering. Browser scenarios cover real frontend-to-backend interaction, synthetic microphone multi-turn capture, denied/delayed permission, isolated context, approved fixture replay and evaluation. Deterministic fixtures are never benchmark evidence. See [test coverage](test-coverage.md).

Tested environment: Python 3.14.0, Node 22.20.0, npm 11. Dependency versions are locked in uv.lock and package-lock.json. npm 10 encountered an optional-peer resolver defect; npm 11 completed installation with normal peer checks enabled.

## Real Foundation evidence and current availability

[model-smoke-results.json](model-smoke-results.json) records the exact discovered deployment identities, request IDs and outputs. The latest recorded check began at 2026-12-14T20:29:03Z:

| Check | Measured wall time | Outcome |
|---|---|---|
| Gemma text understanding | 4,051 ms | Valid semantic JSON |
| Gemma synthetic speech understanding | 6,835 ms including test-speech generation | Valid semantic JSON |
| Silero VAD on that speech | 137 ms | Actual speech segments returned |
| LiveKit acoustic turn detection | 1,826 ms | Actual turn events returned |

Synthetic test speech was generated through the Foundation gateway's Pocket TTS deployment and discarded. This does not enable assistant speech. A prior malformed audio response was correctly rejected; a stricter instance-value prompt passed the subsequent explicit rerun without coercion or automatic retry.

At the final live availability check, nothing was listening on 127.0.0.1:18000. The studio correctly displays gateway unavailability. Restore the existing authorized Foundation gateway/tunnel before new inference. No worker setup or access expansion was performed. Earlier successful evidence is not presented as current availability.

## Screenshots

These are actual production frontend/backend screenshots captured by the deterministic browser suite. The model fixture is visibly labeled; they demonstrate the interface, not model quality.

![Overview](screenshots/overview.jpg)
![Actual LangGraph architecture](screenshots/architecture.jpg)
![Execution debugger](screenshots/debugger.jpg)

## Limits and extension points

Continuous perception is experimental pending broader real speech, long-pause, device/browser and target-runtime throughput qualification. The initial suite is not an audio endpoint-quality benchmark. SQLite writes are synchronous, the outbox has no downstream dispatcher, remote worker cancellation is not guaranteed, and trace-retention pruning/fixture cleanup remain future work. The UI exposes node-level inference telemetry, not private model internals or a complete nested worker-span hierarchy.

Some advanced research features remain in the [implementation ledger](implementation-status.md), including richer graph subgraph controls, large-history pagination/retention, detailed model probability plots where supported and benchmark datasets. Future task, permissioned tool, context-builder, reminder, dialogue and playback modules are intentionally planned. This report does not claim that every advanced feature in the extended specification is finished.

## Run and maintain

Use [Development guide](development-guide.md). After installation/configuration: `make build` then `make serve`; open http://127.0.0.1:8000. Run `make test`, `make frontend-test`, `make build`, `make lint`, `make contracts-check` and `make e2e` for verification. Real checks are separate: `PYTHONPATH=voice_agent/src uv run --frozen python scripts/smoke_gateway.py`.

Future changes must follow [AGENTS.md](../AGENTS.md), [coding guidelines](coding-guidelines.md), [documentation guidelines](documentation-guidelines.md), [state ownership](state-ownership.md) and the ledger. No calendar deadline was supplied; acceptance gates govern completion. The repository has not been pushed.
