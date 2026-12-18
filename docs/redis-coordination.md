# Redis coordination and SQLite authority

Set STUDIO_REDIS_URL to a local Redis origin. Credentials remain server-side. Off-loopback connections require TLS. Optional `docker compose up -d redis` starts Redis 7.4 on loopback with a 128 MiB no-eviction bound and AOF persistence. Docker must already be running. The application never starts a VM or changes access automatically.

Default event transport is `redis`. If unavailable, committed SQLite turns/outbox survive and delivery remains pending; coordination is visibly degraded. The explicit `inprocess` setting uses the same SQLite outbox and coordinator as a standalone transport. It is selected deliberately in Settings or STUDIO_EVENT_TRANSPORT, never silently enabled after Redis failure.

## Actual namespaces

All keys start with `voiceagent:v1:`. Projections are JSON strings with a 3600-second TTL. They expose bounded metadata and redacted semantic/task/response records, never raw audio, tensors or credentials.

| Family | Owner / readers | Source of truth | Recovery |
|---|---|---|---|
| session:{id}:understanding | EventRuntime / UI, coordination | SQLite committed turn | Rebuild recent committed state |
| session:{id}:response | EventRuntime / UI | SQLite response records | Rebuild recent response metadata |
| session:{id}:live | EventRuntime / UI | Runtime events or SQLite snapshots | Disposable metadata; no invented history |
| task:{id}:projection | EventRuntime / UI | SQLite tasks/results | Rebuild recent records |
| prompt:{id}:active | EventRuntime / UI | SQLite active prompt references | Refresh after activation/restart |
| configuration:active | EventRuntime / UI | SQLite versioned configuration | Refresh after configuration change/restart |
| runtime:initialized | EventRuntime | Initialization marker only | Absence triggers projection reconciliation |

Streams are `stream:understanding`, `stream:committed_turns`, `stream:task_events`, `stream:response_events`, and `stream:diagnostics`. Only streams with actual published events appear in inspection. Entries have stable application event IDs, event types and redacted JSON. Streams use approximate 10,000-entry retention; unprocessed committed work remains in SQLite and missing stream entries are republished.

The `agent-orchestration-v1` consumer group reads committed events, acknowledges only after coordinator completion, and reclaims abandoned pending messages after 30 seconds. Durable SQL idempotency prevents duplicate tasks/outcomes after a lost acknowledgment. Transport is at-least-once, not exactly once. Publication progress and attempts are recorded in outbox_delivery. Unexpected handler/consumer exceptions use the same durable attempt budget as expected delivery errors; task cancellation propagates rather than consuming that budget. Reclaim scans retain the returned cursor across bounded batches and reset after Redis/group recreation. Five failed attempts leave work pending with an error; POST /redis/retry explicitly resets a selected delivery attempt counter without editing task state.

Redis failure does not erase authoritative records. After restart the worker recreates groups, reconciles unprocessed publication and rebuilds bounded recent projections. Actual long-running/multi-worker performance still needs live qualification. Automated recovery tests use a disposable fakeredis instance and are labeled deterministic.

Redis Explorer uses paginated SCAN only in the approved namespace, bounded XRANGE/XINFO/XPENDING inspection, and explicit refresh. No arbitrary command console, FLUSHALL or unrestricted key editing is exposed. SQLite Inspector exposes fixed table names with bounded pagination and never executes user SQL.

AOF may retain redacted semantic/task/response projection contents beyond their live TTL until Redis rewrites its persistence files. SQLite retains committed semantic text, task/results, prompts, responses and traces. No cross-thread personal memory is created. Ordinary raw audio remains off; separately approved evaluation fixtures retain only explicitly selected recordings.
