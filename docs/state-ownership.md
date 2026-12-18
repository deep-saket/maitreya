# State ownership

| State | Owner / writers | Readers | Persistence | Lifecycle / recovery |
|---|---|---|---|---|
| Device PCM and resampling cursor | Browser Capture | Capture / upload adapter | None | Cleared on stop/cancel; never recovered |
| Manual WebSocket PCM buffer | Audio socket handler | Explicit finalization boundary | None | 30-second maximum; discarded on disconnect |
| Continuous PCM queue / VAD window / pre-roll / active turn | VoiceController | VAD, acoustic turn checker, finalization | None | Bounded ingress and turn duration; cleared on close; overflow aborts |
| Voice revision / pending finalization | VoiceController | Commit guard, trace/debugger | Revision metadata in trace/turn; audio remains volatile | Resumption cancels pending work; stale guard rejects commitment |
| Session lifecycle | Engine / stop route | UI, graph commitment | SQLite sessions | Restart changes processing to idle; closed rejects commitment |
| Graph state | Engine node functions | Graph and debugger | LangGraph SQLite checkpoints | Isolated thread per turn, linked by session; no automatic resumed inference |
| Context snapshot | Context node | Inference adapter, inspector | Graph checkpoint and trace | Immutable per turn; empty/fixture plus bounded session/capability/task snapshots |
| Model output / semantic proposal | Inference then validation node | Validation / debugger | Checkpoint / redacted trace | Invalid schema never commits |
| Committed understanding | Commit node, Store.commit | UI / state explorer | SQLite turns | Unique trace/turn; immutable |
| Event outbox | Store.commit transaction | EventRuntime / Module 2 consumer and read-only UI | SQLite outbox | At-least-once delivery with durable deduplication; explicit transport health |
| Trace events and mutation diffs | Engine instrumentation | Telemetry / historical debugger | SQLite events | Stable event IDs; global sequence; no frame snapshots |
| Configuration | Validated settings route | Engine snapshot / UI | Versioned SQLite configuration | Changes affect future requests only; conflicting writes rejected |
| UI selection / replay cursor | Zustand / React | UI | Volatile, doc selection in sessionStorage | No authority over semantic state |
| Neural runtime / caches | Foundation serving runtime | Only advertised metadata | Outside studio | Unsupported cache reuse; never serialize tensors |
| Evaluation records | Native fixture evaluator | Evaluation UI | SQLite evaluations | Explicit fixture runs; not generalized benchmark accuracy |

State mutation uses typed graph patches or explicit database transactions. Read-only routes expose allowlisted records rather than SQL. Session close invalidates pending commitment. Automatic speech-resumption invalidation and a commitment guard are implemented and tested with deterministic workers. Broader audio-watermark races need real-runtime qualification. Text response epochs and UI delivery acknowledgment are implemented; actual spoken playback remains unavailable.

The task, prompt, catalogue, response and Redis owners are specified in the [current milestone ownership matrix](streaming-tasks-architecture.md#state-ownership-and-recovery). A committed turn pins the input response epoch, so delayed delivery cannot acquire permission to publish after newer input. In-flight provisional updates use a separate invalidation generation and cannot restore cancelled candidates.

### One-draft snapshot mode

The voice controller owns buffered audio and acoustic timing. The task coordinator owns one ephemeral draft per active turn and rejects stale/repeated revisions using the accepted version and audio boundary. Gemma may propose, never execute. The controller clears the draft on completion or disconnect. The authoritative commit/outbox and task lifecycles remain unchanged.

The VoiceController retains the in-memory candidate across an uncertain or failed acoustic check. The compact understanding result is advisory until validation and the audio watermark guard pass; silence or a worker error cannot commit. Resume or close invalidates the candidate.

The reply coordinator owns the projection from the inspectable session snapshot to model messages. The ordinary conversation projection uses the latest request and only completed, published dialogue from the same session; it keeps the full snapshot for the inspector and does not inject the catalogue. Grounded reply profiles retain their verified data payloads.

VoiceController owns the bounded PCM queue, per-window VAD projection, overlong discard/rearm, and the most recent VAD-confirmed resumption offset. No branch commits without final schema validation and the existing audio watermark/revision guard. The Redis rehydrator replays each bounded newest-first SQLite slice oldest-to-newest to leave the latest session projection visible; the canonical state remains in SQLite.
