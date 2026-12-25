"""Delete closed call data from the studio's authoritative and derived stores."""

import json
import sqlite3

from fastapi import HTTPException
from redis.exceptions import RedisError
from voice_agent.events.runtime import PREFIX, STREAMS


def associated(store, ids):
    marks = ",".join("?" for _ in ids)
    traces = store.rows(
        f"SELECT id, request_id, settings_json FROM traces WHERE session_id IN ({marks})",
        ids,
    )
    requests = store.rows(
        f"SELECT request_id FROM agent_requests WHERE session_id IN ({marks})", ids
    )
    turns = store.rows(
        f"""SELECT id FROM turns WHERE session_id IN ({marks})
        UNION SELECT json_extract(e.payload,'$.turn_id') AS id FROM events e
        JOIN traces t ON t.id=e.trace_id WHERE t.session_id IN ({marks})""",
        ids + ids,
    )
    tasks = store.rows(
        f"SELECT task_id FROM task_records WHERE session_id IN ({marks})", ids
    )
    outbox = store.rows(
        f"""SELECT o.event_id,d.redis_id FROM outbox o
        JOIN turns t ON t.id=o.turn_id LEFT JOIN outbox_delivery d ON o.event_id=d.event_id
        WHERE t.session_id IN ({marks})""",
        ids,
    )
    return {
        "traces": {r["id"] for r in traces},
        "requests": {r["request_id"] for r in requests + traces},
        "turns": {r["id"] for r in turns if r["id"]},
        "tasks": {r["task_id"] for r in tasks},
        "events": {r["event_id"] for r in outbox},
        "used_redis": any(r["redis_id"] for r in outbox)
        or any(
            json.loads(r["settings_json"]).get("event_transport") == "redis"
            for r in traces
        ),
    }


def matches_entry(fields, ids, related):
    if fields.get("event_id") in related["events"]:
        return True
    try:
        payload = json.loads(fields.get("payload", "{}"))
    except (ValueError, TypeError):
        return False

    def matches(value, depth=0):
        if not isinstance(value, dict) or depth > 3:
            return False
        for key, values in (
            ("session_id", ids),
            ("request_id", related["requests"]),
            ("turn_id", related["turns"]),
            ("task_id", related["tasks"]),
            ("trace_id", related["traces"]),
        ):
            field = value.get(key)
            if isinstance(field, str) and field in values:
                return True
        return any(
            matches(value.get(key), depth + 1)
            for key in ("turn", "task", "result", "response")
        )

    return matches(payload)


async def purge_redis(runtime, ids, related):
    """Delete only app-owned entries whose identity is tied to a selected call."""
    client = runtime.client
    stream_ids = {}
    for stream in STREAMS.values():
        start = "-"
        while True:
            rows = await client.xrange(stream, min=start, max="+", count=500)
            for stream_id, fields in rows:
                if matches_entry(fields, ids, related):
                    stream_ids.setdefault(stream, []).append(stream_id)
            if len(rows) < 500:
                break
            start = "(" + rows[-1][0]

    keys = [
        PREFIX + f"session:{session_id}:{family}"
        for session_id in ids
        for family in ("understanding", "response", "live")
    ]
    keys += [PREFIX + f"task:{task_id}:projection" for task_id in related["tasks"]]
    async with client.pipeline(transaction=True) as pipeline:
        for stream, entries in stream_ids.items():
            if stream == STREAMS["committed_turns"]:
                pipeline.xack(stream, runtime.group, *entries)
            pipeline.xdel(stream, *entries)
        if keys:
            pipeline.delete(*keys)
        await pipeline.execute()


async def purge_checkpoints(saver, ids, turn_ids):
    """Delete by exact turn ID or exact session namespace, never by request text."""
    if saver is None:
        return
    async with saver.lock:
        try:
            await saver.conn.execute("PRAGMA secure_delete=ON")
            # Avoid SQLite expression depth limits for broad call ranges.
            for table in ("writes", "checkpoints"):
                for turn_id in turn_ids:
                    await saver.conn.execute(
                        f"DELETE FROM {table} WHERE thread_id = ?", (turn_id,)
                    )
                for call_id in ids:
                    for pattern in ("agent:", "draft:"):
                        prefix = pattern + call_id + ":"
                        await saver.conn.execute(
                            f"DELETE FROM {table} WHERE substr(thread_id,1,?) = ?",
                            (len(prefix), prefix),
                        )
            await saver.conn.commit()
        except BaseException:
            await saver.conn.rollback()
            raise


def purge_sqlite(store, ids):
    """Dependency-ordered deletes in one transaction."""
    marks = ",".join("?" for _ in ids)
    sessions = f"session_id IN ({marks})"
    turn_ids = f"SELECT id FROM turns WHERE {sessions}"
    trace_ids = f"SELECT id FROM traces WHERE {sessions}"
    task_ids = f"SELECT task_id FROM task_records WHERE {sessions}"
    request_ids = f"SELECT request_id FROM agent_requests WHERE {sessions}"
    with store.lock, store.db:
        store.db.execute("PRAGMA secure_delete=ON")
        for statement in (
            f"DELETE FROM task_results WHERE task_id IN ({task_ids})",
            f"DELETE FROM task_lifecycle_events WHERE task_id IN ({task_ids})",
            f"DELETE FROM processed_events WHERE request_id IN ({request_ids})",
            f"DELETE FROM task_records WHERE {sessions}",
            f"DELETE FROM response_records WHERE {sessions}",
            f"DELETE FROM agent_requests WHERE {sessions}",
            f"DELETE FROM agent_session_epochs WHERE {sessions}",
            f"DELETE FROM outbox_delivery WHERE event_id IN (SELECT event_id FROM outbox WHERE turn_id IN ({turn_ids}))",
            f"DELETE FROM outbox WHERE turn_id IN ({turn_ids})",
            f"DELETE FROM fixture_runs WHERE trace_id IN ({trace_ids})",
            f"DELETE FROM events WHERE trace_id IN ({trace_ids})",
            f"DELETE FROM turns WHERE {sessions}",
            f"DELETE FROM traces WHERE {sessions}",
            f"DELETE FROM call_records WHERE {sessions}",
            f"DELETE FROM sessions WHERE id IN ({marks})",
        ):
            store.db.execute(statement, ids)


async def purge_calls(app, ids: list[str]) -> int:
    """Purge an already selected batch; reject active calls and unknown IDs."""
    selected = list(dict.fromkeys(ids))
    if not selected:
        return 0
    state = app.state
    store, runtime = state.store, state.event_runtime
    marks = ",".join("?" for _ in selected)
    async with runtime.tick_lock:
        rows = store.rows(
            f"""SELECT s.id,s.status FROM sessions s JOIN call_records c ON s.id=c.session_id
            WHERE s.id IN ({marks})""",
            selected,
        )
        if len(rows) != len(selected):
            raise HTTPException(404, "One or more saved calls were not found.")
        if any(
            r["status"] != "closed" or r["id"] in state.voice_sessions for r in rows
        ):
            raise HTTPException(409, "End active calls before deleting them.")
        related = associated(store, selected)
        if runtime.get_settings().event_transport == "redis" or related["used_redis"]:
            try:
                await purge_redis(runtime, set(selected), related)
            except (RedisError, OSError) as error:
                raise HTTPException(
                    503,
                    "Call deletion needs Redis to remove saved traces. Try again when it is connected.",
                ) from error
        try:
            await purge_checkpoints(
                state.engine.graph.checkpointer, selected, related["turns"]
            )
            purge_sqlite(store, selected)
        except (sqlite3.Error, OSError) as error:
            raise HTTPException(
                503, "Call deletion did not finish. You can safely retry."
            ) from error

        for call_id in selected:
            state.engine.locks.pop(call_id, None)
            state.agent.clear_voice_draft(call_id)
            state.agent.voice_handoff.clear(call_id)
            for mapping in (
                state.agent.provisional,
                state.agent.provisional_epochs,
                state.agent.provisional_revisions,
                state.agent.last_engagement,
            ):
                mapping.pop(call_id, None)
        for request_id in related["requests"]:
            state.agent.request_locks.pop(request_id, None)
    return len(selected)
