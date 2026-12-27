# API reference

FastAPI generates `/openapi.json`. `/docs` serves Swagger UI using the locally installed `swagger-ui-dist` assets under `/vendor/swagger/`; it does not fetch a CDN or remote validator. Install frontend dependencies before opening this API viewer. The documentation center serves repository Markdown through an allowlisted document index.

The authoritative endpoint definitions are in [app.py](../voice_agent/src/voice_agent/backend/app.py). Critical session, settings and execution responses use Pydantic contracts; `/api/v1/contracts` exports the additional state/event schemas. Some inspection routes still return dictionaries. OpenAPI and generated TypeScript live in docs/openapi.json and frontend/src/generated/api.ts; make contracts and make contracts-check regenerate/check schema drift. Some new inspection payloads still have handwritten frontend views.

HTTP and WebSocket access is loopback-only by default. An optional `STUDIO_PUBLIC_ORIGIN` admits one validated exact HTTPS origin and its public Host behind an authenticated tunnel; it does not add an authentication scheme or read-only role to the application. Unknown Hosts and cross-origin mutations remain rejected, and WebSockets require an allowed Origin. See [external access](public-access.md) for the edge authentication boundary.

## REST routes

All routes below use the `/api/v1` prefix.

| Group | Routes |
|---|---|
| Runtime | `GET /health`, `GET /capabilities`, `GET /models`, `POST /models/diagnostics` |
| Configuration | `GET /settings`, `PATCH /settings`, `GET /context/fixtures`, `GET /contracts` |
| Sessions | `GET/POST /sessions`, `GET /sessions/{id}`, `POST /sessions/{id}/stop`, `GET /sessions/{id}/turns` |
| Inputs | `POST /sessions/{id}/input/text`, `POST /sessions/{id}/input/audio` |
| Records | `GET /turns`, `GET /turns/{id}/state`, `GET /state` |
| Traces | `GET /traces`, `GET /traces/{id}`, `GET /traces/{id}/events`, `GET /traces/{id}/export`, `POST /replay` |
| Architecture | `GET /architecture?level=system\|module-1\|module-2\|module-3`, `GET /graphs/understanding`, `GET /graphs/orchestration` |
| Isolated models | `POST /playground/understanding`, `POST /playground/vad`, `POST /playground/turn_completion`, `POST /playground/turn_projection` |
| Research | `GET /evaluations`, `GET /documentation`, `GET /documentation/{id}` |

Settings updates carry the current version; stale versions return `409`. Wrong input modalities and invalid PCM return `422`. Isolated gateway failures return `503`; graph execution preserves a failed trace and returns an error with no committed turn. Missing records return `404` where the corresponding route checks existence. Replay distinguishes recorded event playback from a retained-text rerun with new IDs and current configuration. Ordinary audio rerun is unavailable; a separately approved audio fixture can be replayed as a new execution.

## Telemetry WebSocket

Connect to `/api/v1/ws/telemetry?after=N` from an allowed loopback studio origin or the explicitly configured HTTPS public origin. The initial `snapshot` gives authoritative session records. Subsequent `EventEnvelope` messages contain `type: event`, `schema_version: 1`, the global `sequence`, and a `TraceEvent`. The event also carries its sequence for the current frontend client.

Reconnect using the last applied global sequence. A client can request `{type: "resync", after: N}`. The frontend rejects stale sequences and duplicate event IDs. Historical events remain queryable over REST. Explicit gap announcements and pagination remain open work; the current read batch is bounded.

## Manual audio WebSocket

`/api/v1/ws/audio/{session_id}` accepts bounded manual turns. Initial `ready` advertises mono PCM16LE at 16 kHz. Send `frame` with increasing `sequence` from zero and base64 `data`; a frame is at most 16,000 bytes (500 ms). `end_input` explicitly finalizes one turn and returns `result`. `cancel` clears the current buffer and resets its sequence. The connection can process successive turns. The browser's manual record button currently submits complete WAV over HTTP instead.

## Continuous voice WebSocket

`/api/v1/ws/voice/{session_id}` runs the experimental acoustic controller outside LangGraph. The first message is `start` with exact `vad_id`, `turn_id` and `understanding_id` deployments. The backend checks capability compatibility and returns `ready` before microphone frames are sent.

Frames contain `type: frame`, a strictly increasing `sequence`, a monotonically increasing `timestamp_ms`, and 1,280 bytes of base64 mono PCM16LE at 16 kHz (40 ms). Ingress is bounded; backlog aborts rather than silently dropping audio. The controller emits `voice_status`, model/commit `result`, and explicit `error` messages. VAD windows, pauses, acoustic turn predictions and commitment remain distinct observations. The configured turn score is a model score, not a calibrated probability.

`simulated_playback` with boolean `active` changes only the labeled barge-in test fixture. It produces no assistant speech. `end` or a disconnect closes the voice connection and discards incomplete audio. No disconnect is treated as a request to commit.

Gateway keys, individual worker endpoints and arbitrary filesystem, SQL or shell execution are not exposed as UI APIs.

## Research and evaluation endpoints

GET/POST /api/v1/audio-fixtures implements separately approved evaluation-audio retention. POST requires name, validated audio and approved:true. GET /audio-fixtures/{id}/audio serves only retained inputs; POST /audio-fixtures/{id}/runs creates fresh execution IDs. The store is bounded at 50 files / 100 MiB. Ordinary live audio stays unretained.

GET /traces/{id}/checkpoints reads up to 50 actual LangGraph snapshots; GET /source/{component_id} resolves only version-controlled registry source references. Arbitrary files cannot be read. GET /evaluation-datasets and POST /evaluations run the native fixture evaluator; per-run JSON/CSV exports preserve actual results and label their limitations.

Settings PATCH requires the version edited and preserves unspecified settings. Isolated understanding accepts its own context_provider/fixture_id and optional bounded generation overrides without changing global configuration. Telemetry snapshots include latest/earliest sequence and reset_required for a restarted database.

## Tasks, responses, prompts and inspection

All routes use /api/v1. Pydantic owns request validation; OpenAPI is authoritative for fields.

| Group | Routes / behavior |
|---|---|
| Capabilities | GET /capability-registry; POST /capability-registry/{id}/enabled persists a future-proposal override. /capabilities remains model protocol metadata. |
| Tasks/results | GET /tasks with session_id/status; GET /tasks/{id} includes history/result/request/responses; GET /results with optional session_id |
| Responses | GET /responses with optional session_id; POST /responses/{id}/ack accepts session identity; POST /responses/cancel increments an epoch without cancelling durable tasks |
| Provisional events | POST /understanding/events accepts revision-aware provisional/invalidation events only; committed event injection is rejected |
| Prompts | GET /prompts, GET /prompts/{id}?version=N; POST /{id}/versions, /activate, /preview, /test. Test is isolated text inference and creates no turn/task. |
| Catalogue | GET /catalogues; POST /catalogues/import, /catalogues/derive, /catalogues/rollback, /catalogues/{version}/activate; GET /catalogues/schema, /catalogues/{version}/original, /catalogues/{version}/diff; GET /knowledge, /knowledge-sources; POST /matching |
| Redis | GET /redis/status, /keys (literal application prefix/SCAN cursor), /streams; POST /redis/retry resets only one known delivery attempt counter |
| SQLite | GET /storage/tables; GET /storage/records?table=sessions&offset=0&limit=30; fixed tables only, limit ≤100, no audio BLOB or arbitrary SQL |
| Text playground | POST /playground/text uses the text-only adapter and isolated messages, with no task/session mutation |

Assistant text is delivered as complete response records, polled by the UI. Native token streaming is unsupported by the current Foundation contract; no synthetic deltas are emitted. UI acknowledgment only records rendering, not reading or hearing. Optional voice-connection synthesis/playback is reported separately in voice events; text publication alone does not prove speech delivery. Invalid profile/version/catalogue identities return explicit errors; failed model prompt tests cannot activate a profile.

### Opt-in voice proposal diagnostics

When partial-understanding snapshots are enabled before a call, the existing voice WebSocket provisional message includes the advisory proposal and the current draft (server ID, version, audio boundary, revision and optional objective). Live Activity receives VOICE_DRAFT_PROPOSAL, with state before/after and the coordinator's decision. The read-only State Explorer includes active drafts; none of these diagnostics are durable task or reply records.

A confident acoustic result proceeds directly to understanding. An uncertain acoustic result or unavailable/timed-out detector preserves the candidate and allows one Gemma completion check after a longer VAD pause (3 seconds by default). No acoustic retry is sent for that speech revision. Resumed speech invalidates the candidate; an incomplete decision leaves the microphone listening.

For ordinary replies the model receives bounded dialogue in user/assistant roles and the latest request as a user message. The inspection snapshot is intentionally broader than that model payload; successful generation metadata records the actual model messages. A failed or unpublished response is not included in future dialogue history. Grounded replies retain verified facts and evidence separately from conversation.

Continuous audio treats exact digital zero as known silence without claiming a model prediction. Nonzero frames still go to the selected DGX VAD. When queues are backed up, up to three already-buffered windows may be checked in one request; results are projected back onto ordered windows with no skipped samples. A spoken overlength abort discards that turn and rearms after a quiet interval without closing the microphone. Unfinished semantic holds and the optional resumed-slice check do not publish or commit a task by themselves. An unresolved voice reference can show a transient clarification in the studio; this is not a durable assistant response.

### Readiness and capture ownership

GET /playground/readiness returns typed gateway, coordination and operation-specific role checks, compatible choices and explicit blockers. Query overrides select exact audio/VAD/turn identities without persisting configuration. It does not run inference or imply worker reachability. Saved incompatible identities remain blocked instead of silently selecting another model. The browser starts capture only after the profile is ready and locks competing manual/automatic input lifecycles until completion/cancel. VAD output intervals must be finite, ordered and bounded by the actual submitted clip.


Provisional voice messages can include handoff metadata. The trace emits VOICE_HANDOFF_STARTED, VOICE_HANDOFF_READY, VOICE_HANDOFF_SUPERSEDED and VOICE_HANDOFF_FAILED. These describe preparation, not durable task or reply state.


Automatic acoustic turn finalization uses the versioned module1_live_final compact schema (turn_shape, speech_act, and objectives). VOICE_FINAL_TIMEOUT is a non-terminal voice status. VOICE_CLARIFICATION_NEEDED is an ephemeral clarification; neither commits a turn.

### Saved calls
- Start a fresh continuous-voice session with `retain_call: true` in its WebSocket start message to opt into input-only recording. The Calls page discloses retention before microphone access. Programmatic callers that omit the flag remain non-retaining. This is separate from the always-false turn checkpoint retention setting.
- `GET /api/v1/calls` lists saved calls. `GET /api/v1/calls/{id}` groups actual events into numbered speech attempts, including incomplete and failed attempts, with final semantic state and published text when present.
- `GET /api/v1/calls/{id}/audio` serves a private, non-cacheable mono PCM16 16 kHz WAV with byte ranges. Recordings are available after hang-up and limited to 20 minutes. Past calls without recording are not reconstructed; a process crash before finalization leaves an interrupted card without a sample.
- `POST /api/v1/calls/delete` takes one selector: `{"ids":["…"]}`, `{"from":"…","to":"…"}` (timezone-aware, inclusive start/exclusive end), or `{"all":true}`. Active calls are blocked. A relevant Redis or checkpoint failure prevents reporting success. Operator-managed backups and independent fixtures are outside this operation.
- New retained calls can expose `steps[].clip_url`; `GET /api/v1/calls/{id}/clips/{clip_id}/audio` serves the exact PCM passed to that listener invocation as WAV, not a guessed slice. Listener recordings have an independent 64 MiB per-call cap and are deleted with the parent call. Missing links on old events are not backfilled. `reply_source` describes the separate text reply, including its model, prompt and source task count when available.

### Spoken output on a call
The voice WebSocket start accepts optional `speak_replies: true`. Maitreya sends `assistant_audio` frames with playback ID, `kind` (reply or acknowledgment), sample rate and base64 PCM16 little-endian mono data. `assistant_audio_done` ends a stream while allowing queued audio to finish; `assistant_audio_stop` discards buffered playback, and `assistant_audio_unavailable` leaves the text usable. These events do not create tool tasks or retained output audio.

`progressive_replies` is an independent strict boolean start option. Calls sends true by default; explicit false disables snapshots even when recording. If omitted, the server uses existing global settings or the archived-call default. The ready message returns its effective value and interval. Enabled calls use delta snapshots by default with no dependency on PCM retention; a supplied `snapshot_input_mode` can select cumulative instead. `VoiceSessionOptions`, `EarlyResponseContext` and `EarlySpeechCandidate` are exported by `/api/v1/contracts`.

Module 1's `heard_fragment` is extracted meaning, not an answer or guaranteed transcript. Module 3 emits `VOICE_RESPONSE_CONTEXT`, `VOICE_EARLY_SPEECH_PROPOSED`, `VOICE_EARLY_SPEECH_DECISION`, `VOICE_EARLY_SPEECH_SELECTED` and `VOICE_EARLY_SPEECH_DISCARDED`. Inspect `chunk_id`, draft/revision, actual model input, candidate kind/basis and explicit reason. A proposed/selected candidate is not proof of playback. Interim TTS uses `kind: progress` with `progress_kind: answer_prefix` in its events. Scheduling and rendered-phrase receipts apply to interim output too. `VOICE_REPLY_CONTINUATION` records exact-prefix omission from speech only; written responses remain complete. These asynchronous components are separate from exported compiled LangGraph topology.

Saved response-proposal steps include `model_messages` for the actual public prompt/input, without hidden reasoning or audio. Compatible chunks retain original playback provenance; changed meaning and bounded provenance eviction stop old buffers. Final text publication preempts interim playback; commitment alone does not. Invalid final schema emits a one-shot `VOICE_CLARIFICATION_NEEDED` with `reason: interpretation_failed` and no committed turn. Failed snapshots require fresh speech before another attempt.

`VOICE_DRAFT_PROPOSAL.context_snapshot.recent_exchange` records the compact same-session dialogue actually supplied to chunk hearing. It contains at most four user/assistant messages, each at most 320 characters; interrupted assistant content uses confirmed rendered phrases. The early response context uses the same projection with a 480-character message bound. This adds no cross-call memory or audio retention. See [memory flow](chunk-response-memory.md).

Saved-call steps can include monotonic-derived `duration_ms` and call-relative `timing_start_ms` alongside the event's `at_ms`. Partial snapshots include their actual input slice and prior cursor; new recorded calls default to delta, and an isolated comparator can set `snapshot_input_mode: "cumulative"` on start. A client that schedules the first final reply frame may send `assistant_playback_timing` with the current `playback_id` and `schedule_delay_ms`; it is accepted once per reply and describes scheduler, not device, timing.

### Call archive consent and responsive cancellation

The voice start message can set `archive_call:true` to save call metadata/text/events without raw audio. `retain_call:true` is an explicit opt-in to microphone PCM and exact listener clips and also enables the archive for older clients. The normal UI defaults retention off and provides a per-call checkbox. Metadata-only completed calls preserve duration but have no input/clip audio endpoint. Playback output is never stored as the call's microphone recording. Recording remains bounded per call; aggregate retention policy is tracked separately.

Response cancellation and interruption do not wait on the event dispatch lock. They validate the open session and invalidate its epoch promptly; provisional graph updates remain coordinated with purge. Committed `call_draft_id` fences reuse of the exact draft's preliminary read-only result.
