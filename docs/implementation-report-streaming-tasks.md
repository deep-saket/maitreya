# Task orchestration and conversation implementation report

17 December 2026, Asia/Kolkata. The code, UI, persistence, tests and documentation for the deterministic milestone slice are implemented and reviewed. The normal studio is running at http://127.0.0.1:8000. Full live acceptance remains blocked by the unavailable Foundation gateway and Redis; no new live-model success is claimed. The exact request is preserved in [requirements-streaming-tasks.md](requirements-streaming-tasks.md).

## Delivered behavior

Module 1 retains direct audio understanding, API-backed Silero VAD/LiveKit turn checks, ordered AudioWorklet capture, revision/commit barriers, manual input and default audio privacy. New optional semantic fields expose domain relevance, references, candidate capabilities and provenance. Debounced, bounded partial-WAV snapshots are available as an experimental opt-in; they are complete requests, not native incremental decoding. Invalidated snapshots cannot restore provisional state or create tasks.

Module 2 is a compiled LangGraph consuming committed SQLite identities through an outbox. It routes conversation/clarification/unsupported/missing-domain requests and independent research objectives, persists versioned idempotent tasks, dispatches injected READ_ONLY handlers, validates results and publishes response state. A repeated committed event retrieves the same task/result. A new request may create its own task. Worker recreation and lost Redis state preserve committed identities. Unexpected graph failures remain visible/pending; no unrestricted enterprise action interface exists.

Module 3 calls the Foundation text-only adapter, with bounded same-session context and pinned prompts. Verified research data passes a conservative extractive grounding gate; unsupported additions fall back to the stored canonical answer with source-review qualifications. This is not comprehensive factual verification. Model failure is recorded; available verified answers can still be displayed as canonical fallback. General conversation requires the configured text deployment. Input epochs suppress stale generation/publication without cancelling independent durable tasks. UI publication and rendering acknowledgment are distinct from future spoken delivery.

The studio now has sixteen sections. Added Task Manager, Capability Registry, Research Knowledge Catalogue, Prompt Studio, Redis Explorer and SQLite Inspector. Existing architecture/debugger/state/model/playground/settings views expose new actual records, graph selection, text generation, context and metadata. Assistant speech/TTS remain explicitly unavailable. Prompt/model tests are isolated from tasks and global session context.

## Architecture and records

See [architecture and state ownership](streaming-tasks-architecture.md), [actual graph nodes/edges](langgraph-execution.md), [SQLite schemas/recovery](storage-and-recovery.md), [Redis namespace/streams](redis-coordination.md), [API contracts](api-reference.md) and [ADR 012](adr/012-tasks-prompts-and-delivery.md). The runtime exports 18 task-graph nodes including START/END, and 19 edges. Conditional paths separate provisional candidates, committed supported tasks and conversation. Conceptual diagrams remain separate from compiled topology.

SQLite is authoritative for committed turns, request identities, processed events, tasks/results/lifecycle, response epochs/records, immutable prompt versions, active prompt references and configuration. Task/result/outbox writes are atomic. A shared connection lock prevents another thread's write from committing an unfinished transaction. LangGraph uses a separate SQLite checkpointer; it does not share application transactions. Redis is an at-least-once transport with bounded streams, consumer acknowledgments/reclaim and disposable TTL projections; in-process mode is an explicit alternative using the same consumer. There is no silent failure fallback. Raw live audio is absent from these stores.

The research domain is isolated in plugins/audio_llm_research_demo and composed only at bootstrap. Two version 1.0.0 capabilities are registered: research.qa.retrieve and research.paper.retrieve. Their validated input/output schemas, handler identifiers and policy metadata are inspectable. Disabled plugins/capabilities cannot create new research tasks; ordinary conversation remains independent.

## Catalogue and prompts

The original supplied JSON is preserved byte-for-byte at data/catalogues/audio_llm_demo_qa_catalogue.json. Source SHA-256: `8c404708ff7959af57bf2fb3a04221cd7149f8ac4b831a5656a4549bf586c82e`. Import validates schema, stable keys, duplicate questions/aliases and evidence references; repeated import is idempotent. Runtime derives 22 questions and 11 sources. Seed version 0.1.0 is immutable; experimental derived versions support diff, activation and rollback in an isolated .catalogue database. Review status remains “seed from primary abstracts/report openings; not full-paper review.” No paper facts were regenerated or independently researched. See [plugin details](research-demo-plugin.md).

Eight versioned application prompt profiles are operational: module1_audio, typed_understanding, module1_provisional, grounded_response, general_conversation, clarification, unsupported_request and provisional_engagement. Fresh normal runtime profiles are v1. Prompt Studio supports immutable drafts, variables/rendered preview, isolated tests, activation, historical rollback, comparison and export. In-flight calls keep their snapshot. Deterministic matching/handlers have no hidden LLM prompt. Internal serving templates/caches are not invented or exposed.

Context separates capability metadata, bounded conversation and operational tasks. Defaults retain six dialogue pairs within 10,000 characters. Only same-session published responses enter conversation; cancelled text is excluded. Knowledge-key follow-ups use bounded published topics. No personal or cross-thread memory is implemented.

## Executed verification

| Command / evidence | Final outcome |
|---|---|
| PYTHONPATH=voice_agent/src .venv/bin/pytest voice_agent/tests -q | 60 passed, 7.13 seconds |
| npm test --prefix voice_agent/frontend | 8 passed across 3 files |
| npm run test:e2e --prefix voice_agent/frontend | 11 passed, 18.3 seconds |
| npm run build --prefix voice_agent/frontend | Strict TypeScript and production Vite build passed |
| make lint | Ruff lint/format and Prettier passed after a test-style fix |
| scripts/check_contracts.py | Exported OpenAPI matches application; generated TypeScript refreshed |
| scripts/evaluate_matching.py | 61/61 deterministic catalogue fixtures |
| Normal app /health, /models, /redis/status, /catalogues, /prompts, /graphs/orchestration | Studio/SQLite/catalogue/prompts/graph available; Foundation and Redis unavailable |

The browser suite uses temporary storage and a visibly labeled deterministic model fixture. It preserves original microphone/permission/replay tests and adds catalogue/matching/prompt editing, actual task/result/response publication and inspectors. Backend tests include task/result/event deduplication, worker recreation, session isolation, redaction/audio privacy, immutable versions, stale epoch suppression, delayed-delivery cancellation, provisional invalidation races and shared-transaction isolation. [Coverage](test-coverage.md) identifies remaining depth.

Review found and fixed incorrect capability routes/fields, a concurrent catalogue SQLite failure, duplicate text-selector labels, an incorrect acknowledgment condition, missing rendered context, stale provisional repopulation, fresh epochs on delayed outbox delivery, snapshot cancellation/reset and cross-thread transaction interference. Initial browser assertions failed on catalogue concurrency and ambiguous selectors; the final rerun passes. One Ruff test-style violation was fixed; final lint passes. A diagnostic script initially expected the internal graph envelope rather than the public nodes/edges contract; corrected runtime inspection passes.

Measured finite matching latency: p50 0.207 ms, p95 0.426 ms across 61 fixture queries. [matching-evaluation.json](matching-evaluation.json) records each query/outcome and the catalogue hashes. These timings do not establish generalized semantic accuracy, audio endpoint quality, Gemma response latency or sustained capacity. No new end-to-end performance numbers were invented.

## Model and runtime evidence

Current [runtime diagnostics](streaming-runtime-diagnostics.json) found no reachable Foundation gateway at 127.0.0.1:18000 and no Redis at 127.0.0.1:6379. redis-server is absent and the installed Docker client had no running Docker daemon. No VM, worker or replacement provider was started. Redis deterministic recovery uses fakeredis and is not a live-server qualification.

The configured roles remain API-backed Silero VAD v6, LiveKit Turn Detector v1.1-mini, the existing audio-language deployment and the user's Gemma text deployment. Actual current IDs are unknown until the gateway returns; runtime discovery and exact pinning are mandatory. [Historical model smoke evidence](model-smoke-results.json) records actual 15 December identities and four successful understanding/VAD/turn checks. It is not evidence for this milestone's current response path.

Foundation console chat uses stream:false. Native text/audio incremental decoding, persistent inference/cache handles and worker-side cancellation are unsupported or unverified. The UI presents complete text responses without simulated token streaming. Optional snapshots and engagement default off. Long-pause speech correctness, real engagement behavior, target-runtime throughput, multi-worker Redis recovery and broad natural-language/factuality evaluation remain unqualified. Full memory, enterprise actions, TTS and spoken playback are intentional future modules.

## Screenshots

Actual built UI captured by the deterministic browser suite. The fixture label distinguishes interface verification from live model evidence.

![Research catalogue](screenshots/catalogue.jpg)
![Versioned Prompt Studio](screenshots/prompts.jpg)
![Committed research task and text response](screenshots/conversation.jpg)

## Files and extension points

Introduced backend packages: orchestration/{graph,schemas,selector,registry,task_repository}.py; response/{coordinator,context,schemas,validator,engagement_policy}.py; prompts/registry.py; events/runtime.py; plugins/base.py; plugins/audio_llm_research_demo/{catalogue_importer,knowledge_repository,question_matcher,capability_definitions,handlers,context_provider}.py, manifest.yaml and prompt documentation. Package __init__ files expose their public interfaces.

Introduced routes: backend/{agent_api,prompt_api,inspection_api,catalogue_api}.py. Extended backend/app.py, api_contracts.py, research.py, core.py, contracts.py, foundation.py, storage.py, voice.py, architecture.py and cli.py to compose the shared core and expose real contracts/records.

Introduced frontend pages: TaskManager.tsx, Capabilities.tsx, KnowledgeCatalogue.tsx, PromptStudio.tsx, RedisExplorer.tsx and SQLiteInspector.tsx; AssistantResponses.tsx, studioTypes.ts and its tests. Extended main navigation, Playground, Settings, Overview, Architecture, Debugger, styles and generated API types. Extended e2e/studio.spec.ts and tests/fixture_server.py; added test_agent_milestone.py and API checks.

Added exact seed data, requirements snapshot, compose.yaml, matching evaluation script/evidence, runtime diagnostics, architecture/plugin/Redis documentation, ADR and this report. Updated dependencies/locks, environment example, README, implementation ledger, API/context/storage/ownership/development/model/test documentation. Existing initial-studio documentation and historical evidence remain available. The local repository has untracked implementation files from its initial build; this report describes the milestone delta, not a claim of an existing Git commit. No push was made.

Decisions without further user guidance: use isolated SQLite for demo data, deterministic lexical matching with explicit uncalibrated scores, exact canonical fallback for grounding, Redis default with explicit standalone mode, bounded context, and opt-in snapshot/engagement behavior. No calendar deadline was invented.

## Startup

```sh
uv sync --frozen
npx --yes npm@11 ci --prefix voice_agent/frontend
# Fresh installation only; preserve an existing .env:
cp -n .env.example .env
# Configure the existing Foundation origin/key locally.
make build
# With Docker already running, or use an existing Redis:
docker compose up -d redis
make serve
```

Open http://127.0.0.1:8000. Select exact compatible understanding, text-response, VAD and turn deployments in Settings. For deliberate standalone coordination select inprocess there; STUDIO_EVENT_TRANSPORT only sets fresh-database defaults. Restore the existing gateway/tunnel for inference. VAD and turn detection both use Foundation APIs. Keep credentials in ignored .env. See [development guide](development-guide.md) for microphone formats, tests and troubleshooting.
