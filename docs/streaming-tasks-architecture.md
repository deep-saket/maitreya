# Streaming understanding, task orchestration and text response

This milestone extends the existing perception Engine rather than replacing it. The executable pipeline is Module 1 understanding → committed SQLite turn/outbox → configured event transport → Module 2 task graph → verified handler result → Module 3 response coordinator. The browser and CLI share these components.

## Module 1

AudioWorklet/device resampling, bounded ordered PCM, Silero VAD, LiveKit acoustic turn checks, revision invalidation and analyzed-audio commitment barriers are preserved. Typed input bypasses acoustic stages. SemanticUnderstandingState adds optional references, domain relevance, candidate capability IDs, context provenance, status and domain_extensions. These fields are advisory; models never create tasks.

The context node separates empty/fixture conversation state, capability registry context, bounded published dialogue and operational task summaries. Prompt references are pinned before inference. Native streaming chat, incremental prefill, cache handles and token deltas are unsupported by the current Foundation contract. No hidden cache access is claimed.

Global experimental snapshot settings remain available. Calls explicitly default progressive replies on, independently of recording, with two-second cadence and a one-second new-audio minimum. Independent WAV/delta requests are bounded to one hearing job and checked by revision. A snapshot may finish alongside acoustic endpointing; unfinished lower-priority work is cancelled before final Gemma inference. Snapshots are not native incremental decoding and never commit turns or tasks. Remote worker cancellation is not guaranteed.

The controller tracks attempted speech separately from successfully consumed delta audio. Failed snapshots require fresh speech before another attempt; trailing silence cannot repeatedly submit the same clip. Invalid final schema prompts one repeat invitation, clears the clip and commits nothing.

Provisional hearing also receives compact `recent_exchange` dialogue from the same session, alongside the accepted objective and previous fragment. One shared projection limits voice context and replaces interrupted assistant content with confirmed rendered phrases. This makes dialogue available for reference resolution before routing/early response generation without adding a persistent memory store. See [chunk responses and memory](chunk-response-memory.md).

## Module 2

`orchestration/graph.py` defines the actual StateGraph. Nodes ingest, validate identity/revision, update request/candidate state, finalize, select capability, build/validate proposals, retrieve/persist tasks, dispatch registered handlers, validate/persist outcomes and publish response state. Conditional edges separate provisional, task and conversational paths. `/api/v1/graphs/orchestration` exports this compiled graph; the UI does not maintain a second executable topology.

Only persisted matching committed turn identities can create tasks. The idempotency key includes request, turn revision, objective, capability and version. SQLite uniqueness and processed_events deduplicate delivery. A genuinely new request may create a new task for the same question. Task statuses are PENDING → RUNNING → COMPLETED/FAILED, with reserved/cancellation states in the typed contract. Completed records are never edited by a UI status field. Only READ_ONLY handlers without approval requirements are dispatched; future enterprise actions are interfaces, not implemented tools.

Routing distinguishes supported retrieval, general conversation, in-domain missing knowledge, clarification, unsupported actions and independently evaluated multiple objectives. The injected research plugin owns matching and source retrieval. Generic orchestration imports only the plugin protocol. Bootstrap is the only composition layer importing the concrete demo.

## Module 3

`response/coordinator.py` uses the text-only Foundation adapter with immutable prompt versions and bounded published session context. It generates research, conversational, clarification and limitation text. Audio cannot enter the text adapter. Retrieved content is data and cannot grant tool permissions.

`response/early.py` owns per-chunk response planning from extracted meaning, bounded dialogue, actual tasks/results and the current verified handoff. It emits typed candidates and explicit provenance decisions, with one cancellable two-second background request using the call's text deployment. Module 1 remains extraction-only. The controller owns quiet-gap selection and interruption; the speaker owns transient PCM and browser receipts. An exact fully rendered answer opening can be omitted from final speech while the durable written answer remains complete. See [ADR0013](adr/0013-response-owned-early-speech.md).

Grounded generation is conservatively accepted only when it preserves the complete canonical answer. Unverified additions/paraphrases fall back to stored answer text, preserving review qualifications. This is an extractive safety gate, not comprehensive factual verification. Scientific source claims are not independently reviewed.

Compatible chunks preserve prepared/playing openings within a bounded provenance scope; changed meaning or eviction explicitly stops old buffers. A final-response watcher waits for published text before preempting matching interim playback, and cancels on resumption/close. Interim synthesis has separate first-frame and continuing-stream budgets. See the [current review and real failures](review-progressive-response-2026-12-25.md).

Response epochs invalidate stale generation when new input or speech resumes. Cancelling a response does not cancel unrelated durable tasks. GENERATED/GENERATING, PUBLISHED_UI, ACKNOWLEDGED_UI, CANCELLED and FAILED metadata distinguish generation and UI receipt. An acknowledgment means the browser rendered the response, not that the user read or heard it. Optional Foundation speech has separate scheduling and rendered-phrase receipts; those are not physical audibility measurements. Complete-response endpoints produce final text, never simulated token deltas.

Engagement is disabled by default. A deterministic pause/cooldown policy waits while speech is active and only permits bounded acknowledgments during suitable incomplete pauses. It consumes actual provisional semantics; acknowledgments cannot create tasks, answer unfinished research questions or claim completion.

## State ownership and recovery

| State | Authoritative owner / writer | Readers | Persistence / lifecycle |
|---|---|---|---|
| Raw audio and VAD/runtime buffers | Audio runtime | Perception adapters | Memory only; discarded on abort/disconnect |
| Provisional semantic/candidate state | Module 1 / Module 2 | Debugger, engagement policy | Revision-bound memory and redacted diagnostics; never a durable task |
| Committed understanding | Engine commit node | Task consumer, UI | SQLite turns and original atomic outbox |
| Capability definitions | Injected registry and validated overrides | Module 1/2, UI | Versioned definitions; SQLite capability_overrides; changes affect new proposals |
| Task state/results | TaskRepository / validated registered handler | Response coordinator, inspectors | Atomic SQLite records, lifecycle events, result uniqueness and outbox |
| Prompt versions | PromptRegistry | Model adapters, Prompt Studio | Immutable SQLite versions plus active reference; in-flight requests pinned |
| Demo catalogue | Isolated KnowledgeRepository | Plugin, catalogue UI | Separate `.catalogue` SQLite database; immutable seed and derived versions |
| Response/epoch state | ResponseCoordinator / TaskRepository | UI, session context | SQLite metadata; epoch checks guard publication |
| Conversation context | Bounded session provider | Understanding and text model | Derived only from same-session published responses; no personal memory |
| Live projections/streams | EventRuntime | Redis Explorer, consumers | Redis TTL/retention; reconstructed from SQLite; never durable authority |
| Neural caches | Foundation serving runtime | Advertised metadata only | Not exposed or serialized by this application |

SQLite task/result writes and outbox insertion share transactions. LangGraph checkpoints use the existing separate saver and do not share those application transactions. Reprocessing uses original committed identities and durable uniqueness, not assumptions of exactly-once transport. Failed delivery stays inspectable; model failure is not a successful generated response. Startup never silently reissues raw audio or unfinished microphone input.

## Source references

Core: `core.py`, `foundation.py`, `voice.py`. Generic orchestration: `orchestration/`. Response policy/context/coordinator: `response/`. Prompt registry: `prompts/`. Event transport: `events/runtime.py`. Bootstrap and validated routes: `backend/app.py`, `agent_api.py`, `prompt_api.py`, `inspection_api.py`. Domain isolation: `plugins/audio_llm_research_demo/`.


With experimental snapshots enabled, a recognized read-only catalogue request can run as an in-memory handoff before the turn commits. See [progressive handoff ADR](adr/0007-progressive-read-only-handoff.md).
