import json

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from redis.exceptions import RedisError
from voice_agent.contracts import Contract
from voice_agent.events.runtime import PREFIX, STREAMS
from voice_agent.storage import redact

router = APIRouter(prefix="/api/v1", tags=["inspection"])
TABLES = {
    "sessions",
    "traces",
    "events",
    "turns",
    "outbox",
    "outbox_delivery",
    "configuration",
    "evaluations",
    "prompt_versions",
    "active_prompt_references",
    "processed_events",
    "task_records",
    "task_results",
    "task_lifecycle_events",
    "response_records",
    "agent_requests",
    "agent_session_epochs",
    "fixture_runs",
    "research_schema",
    "capability_overrides",
}


@router.get("/redis/status")
async def status(request: Request):
    return await request.app.state.event_runtime.status()


@router.get("/redis/keys")
async def keys(
    request: Request, cursor: int = Query(default=0, ge=0), prefix: str = PREFIX
):
    if (
        not prefix.startswith(PREFIX)
        or any(c in prefix for c in "*?[]")
        or len(prefix) > 200
    ):
        raise HTTPException(422, "Use an application-owned literal namespace prefix.")
    client = request.app.state.event_runtime.client
    try:
        next_cursor, names = await client.scan(cursor, match=prefix + "*", count=50)
        values = []
        for key in names[:100]:
            kind = await client.type(key)
            value = None
            if kind == "string":
                raw = await client.get(key)
                if raw and len(raw) < 100000:
                    try:
                        value = json.loads(raw)
                    except ValueError:
                        value = raw
            values.append(
                {
                    "key": key,
                    "type": kind,
                    "ttl": await client.ttl(key),
                    "value": redact(value),
                    "updated_at": value.get("updated_at")
                    if isinstance(value, dict)
                    else None,
                    "source_of_truth": "SQLite or ephemeral runtime; Redis is a projection",
                }
            )
        return {"cursor": next_cursor, "keys": values}
    except (RedisError, OSError):
        return {"cursor": 0, "keys": [], "error": "Redis unavailable."}


@router.get("/redis/streams")
async def streams(request: Request):
    client = request.app.state.event_runtime.client
    result = []
    try:
        for name in STREAMS.values():
            if not await client.exists(name):
                continue
            groups = await client.xinfo_groups(name)
            pending = []
            for group in groups:
                pending.append(
                    {
                        "group": group["name"],
                        "summary": await client.xpending(name, group["name"]),
                        "consumers": await client.xinfo_consumers(name, group["name"]),
                    }
                )
            messages = await client.xrevrange(name, count=30)
            result.append(
                {
                    "key": name,
                    "length": await client.xlen(name),
                    "messages": [
                        {"id": id, "fields": redact(fields)} for id, fields in messages
                    ],
                    "groups": groups,
                    "pending": pending,
                }
            )
        return {"streams": result}
    except (RedisError, OSError):
        return {"streams": result, "error": "Redis unavailable."}


@router.get("/storage/tables")
async def tables(request: Request):
    store = request.app.state.store
    result = []
    for row in store.rows(
        "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name"
    ):
        if row["name"] not in TABLES:
            continue
        name = row["name"]
        result.append(
            {
                **row,
                "row_count": store.rows(f'SELECT COUNT(*) n FROM "{name}"')[0]["n"],
                "columns": store.rows(f'PRAGMA table_info("{name}")'),
            }
        )
    return {"database": "studio", "tables": result}


@router.get("/storage/records")
async def records(
    request: Request,
    table: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
):
    if table not in TABLES:
        raise HTTPException(422, "Table is not approved for inspection.")
    store = request.app.state.store
    if not store.rows(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ):
        raise HTTPException(404, "Table not initialized.")
    rows = store.rows(f'SELECT * FROM "{table}" LIMIT ? OFFSET ?', (limit, offset))
    for row in rows:
        for key, value in list(row.items()):
            if isinstance(value, str) and value[:1] in ("{", "["):
                try:
                    row[key] = json.loads(value)
                except ValueError:
                    pass
    return {
        "table": table,
        "rows": redact(rows),
        "total": store.rows(f'SELECT COUNT(*) n FROM "{table}"')[0]["n"],
        "offset": offset,
        "limit": limit,
    }


class RetryDelivery(Contract):
    event_id: str = Field(min_length=1, max_length=100)


@router.post("/redis/retry")
async def retry_delivery(value: RetryDelivery, request: Request):
    store = request.app.state.store
    if not store.rows(
        "SELECT event_id FROM outbox_delivery WHERE event_id=?", (value.event_id,)
    ):
        raise HTTPException(404, "Delivery event not found.")
    store.write(
        "UPDATE outbox_delivery SET attempts=0,last_error=NULL WHERE event_id=?",
        (value.event_id,),
    )
    return {
        "event_id": value.event_id,
        "status": "retry_requested",
        "authoritative_task_state_changed": False,
    }
