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
| Compact voice dialogue | SessionContextProvider supplies records; shared `recent_dialogue` projects text | Chunk/final hearing and early response planner | Existing bounded text diagnostics; no new memory store | Same-session published dialogue only; four-message view, interrupted content uses rendered phrases; no cross-call recall |
| Model output / semantic proposal | Inference then validation node | Validation / debugger | Checkpoint / redacted trace | Invalid schema never commits |
| Committed understanding | Commit node, Store.commit | UI / state explorer | SQLite turns | Unique trace/turn; immutable |
| Event outbox | Store.commit transaction | EventRuntime / Module 2 consumer and read-only UI | SQLite outbox | At-least-once delivery with durable deduplication; explicit transport health |
| Trace events and mutation diffs | Engine instrumentation | Telemetry / historical debugger | SQLite events | Stable event IDs; global sequence; no frame snapshots |
| Configuration | Validated settings route | Engine snapshot / UI | Versioned SQLite configuration | Changes affect future requests only; conflicting writes rejected |
| Optional public studio origin | Startup `StudioAccess` validation / operator | HTTP and all WebSocket guards | Ignored server environment | Exact HTTPS origin; blank restores loopback-only after restart; edge authentication remains ngrok-owned |
| UI selection / replay cursor | Zustand / React | UI | Volatile, doc selection in sessionStorage | No authority over semantic state |
| Per-chunk response context / candidate | Module 3 EarlyResponsePlanner | Inspector, voice queue | Bounded text/event diagnostics; no audio or committed task | Same-session draft/revision and pinned call configuration; stale/invalid content rejected |
| Early response task / quiet-gap queue | VoiceController | Speaker | Ephemeral | One newest proposal, two-second client deadline; cancel on new input/final priority; expiry/discard events |
| Snapshot attempt boundary / successful delta cursor | VoiceController | Hearing snapshot scheduler | Ephemeral | Fresh speech gates attempts; only accepted snapshots advance delta; silence never retries failed input |
| Interim playback / deferred final watcher | VoiceSpeaker | Browser playback, final response lookup | Ephemeral | Exact draft/revision; preserve interim until text publication, preempt then; resumption/close cancels; bounded provenance eviction stops forgotten buffers |
| Confirmed early opening | VoiceSpeaker browser receipt / response context projection | Final writer and spoken continuation | Rendered-phrase metadata in events | Exact call draft/revision; never infer playback from generation or scheduling |
| Neural runtime / caches | Foundation serving runtime | Only advertised metadata | Outside studio | Unsupported cache reuse; never serialize tensors |
| Evaluation records | Native fixture evaluator | Evaluation UI | SQLite evaluations | Explicit fixture runs; not generalized benchmark accuracy |

State mutation uses typed graph patches or explicit database transactions. Read-only routes expose allowlisted records rather than SQL. Session close invalidates pending commitment. Automatic speech-resumption invalidation and a commitment guard are implemented and tested with deterministic workers. Broader audio-watermark races need real-runtime qualification. Text response epochs and UI delivery acknowledgment are implemented; optional live speech playback has a separate VoiceSpeaker/browser event owner.

The task, prompt, catalogue, response and Redis owners are specified in the [current milestone ownership matrix](streaming-tasks-architecture.md#state-ownership-and-recovery). A committed turn pins the input response epoch, so delayed delivery cannot acquire permission to publish after newer input. In-flight provisional updates use a separate invalidation generation and cannot restore cancelled candidates.

### One-draft snapshot mode

The voice controller owns buffered audio and acoustic timing. The task coordinator owns one ephemeral draft per active turn and rejects stale/repeated revisions using the accepted version and audio boundary. Gemma may propose, never execute. The controller clears the draft on completion or disconnect. The authoritative commit/outbox and task lifecycles remain unchanged.

The VoiceController retains the in-memory candidate across an uncertain or failed acoustic check. The compact understanding result is advisory until validation and the audio watermark guard pass; silence or a worker error cannot commit. Resume or close invalidates the candidate.

The reply coordinator owns the projection from the inspectable session snapshot to model messages. The ordinary conversation projection uses the latest request and only completed, published dialogue from the same session; it keeps the full snapshot for the inspector and does not inject the catalogue. Grounded reply profiles retain their verified data payloads.

VoiceController owns the bounded PCM queue, per-window VAD projection, overlong discard/rearm, and the most recent VAD-confirmed resumption offset. No branch commits without final schema validation and the existing audio watermark/revision guard. The Redis rehydrator replays each bounded newest-first SQLite slice oldest-to-newest to leave the latest session projection visible; the canonical state remains in SQLite.


The provisional coordinator owns one ephemeral catalogue handoff per session. It is not the authoritative task record and never publishes a response.


A missing-reference clarification or inference timeout is emitted by the voice controller, not by the durable reply coordinator. Neither creates a task, response record, or committed user turn.

Saved input audio is owned by the local call archive, not LangGraph, the event stream, the task graph, or the prompt. One recorded call has one fresh session identity. The turn view is a projection of existing trace events, using a stable draft identity across pauses and a trace link for final passes. It shows only proposals and decisions that actually occurred; a snapshot is not an audio transcript.

A live call's VoiceSpeaker owns its playback generation and ID. The published text response remains authoritative. PCM is transient in the Foundation gateway/browser path; archived PCM remains microphone input only. An acknowledgment is neither an objective nor a committed reply.

Call archive metadata and raw PCM have separate consent boundaries. Every chat call may retain text/event metadata; microphone/individual-listener PCM remains NULL/absent until explicit per-call recording opt-in. Browser query caches are disposable projections and are cleared after scoped deletion. Committed call_draft_id links an exact preliminary draft; shared session/revision values alone cannot transfer its result.

For optional [external access](public-access.md), ngrok owns TLS, enforced edge authentication and tunnel lifetime. Temporary credentials/policy files are owner-only and outside the repository; request inspection is disabled. Maitreya continues to own state and Host/Origin validation. No client or forwarded header can expand the allowlist. Authenticated visitors share the current studio's full access; sessions do not become separate user accounts.
