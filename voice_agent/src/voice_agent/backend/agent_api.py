from fastapi import APIRouter, HTTPException, Request
from voice_agent.contracts import Contract
from voice_agent.orchestration.schemas import UnderstandingEvent
from voice_agent.response.schemas import ResponseAcknowledgment, ResponseCancellation

router = APIRouter(prefix="/api/v1", tags=["agent"])


class Enabled(Contract):
    enabled: bool


@router.get("/capability-registry")
async def capabilities(request: Request):
    registry = request.app.state.agent.registry
    return {
        **registry.describe(),
        "enabled": any(p.enabled for p in registry.plugins.values()),
        "context": registry.context(),
    }


@router.post("/capability-registry/{id}/enabled")
async def enable(id: str, value: Enabled, request: Request):
    agent = request.app.state.agent
    definitions = agent.registry.definitions()
    definition = next((d for d in definitions if d.capability_id == id), None)
    if not definition:
        raise HTTPException(404, "Capability not found.")
    agent.registry.set_capability_enabled(id, value.enabled)
    request.app.state.store.write(
        "INSERT INTO capability_overrides VALUES(?,?) ON CONFLICT(capability_id) DO UPDATE SET enabled=excluded.enabled",
        (id, int(value.enabled)),
    )
    return {
        "capability_id": id,
        "enabled": value.enabled,
        "application": "Applies to subsequent proposals; committed task records keep their identity and history.",
    }


@router.get("/tasks")
async def tasks(
    request: Request, session_id: str | None = None, status: str | None = None
):
    return [
        t.model_dump()
        for t in request.app.state.agent.repository.list(
            session_id=session_id, status=status
        )
    ]


@router.get("/tasks/{id}")
async def task(id: str, request: Request):
    repo = request.app.state.agent.repository
    t = repo.get(id)
    if not t:
        raise HTTPException(404, "Task not found.")
    result = repo.result(id)
    out = request.app.state.agent.inspect_request(t.request_id)
    return {
        "task": {**t.model_dump(), "trace_id": out["request"].get("trace_id")},
        "result": result.model_dump() if result else None,
        "history": repo.history(id),
        "request": out["request"],
        "responses": out["responses"],
    }


@router.get("/results")
async def results(request: Request, session_id: str | None = None):
    repo = request.app.state.agent.repository
    return [
        r.model_dump()
        for t in repo.list(session_id=session_id)
        if (r := repo.result(t.task_id))
    ]


@router.get("/responses")
async def responses(request: Request, session_id: str | None = None):
    return [
        r.model_dump()
        for r in request.app.state.agent.responses.list(session_id=session_id)
    ]


@router.post("/responses/{id}/ack")
async def acknowledge(id: str, value: ResponseAcknowledgment, request: Request):
    return request.app.state.agent.responses.acknowledge(
        id, value.session_id
    ).model_dump()


@router.post("/responses/cancel")
async def cancel(value: ResponseCancellation, request: Request):
    # The open check and epoch invalidation are synchronous. A slow reply
    # holding the delivery lock must not block an interruption.
    require_open_session(request, value.session_id)
    return request.app.state.agent.responses.cancel(
        value.session_id, value.turn_id, value.turn_revision
    )


@router.post("/understanding/events")
async def event(value: UnderstandingEvent, request: Request):
    if value.event_type == "TURN_COMMITTED":
        raise HTTPException(
            422, "Committed events are accepted only through the durable outbox."
        )
    if value.event_type != "PROVISIONAL_UNDERSTANDING_UPDATED":
        # These graph events synchronously invalidate the current revision.
        require_open_session(request, value.session_id)
        return await request.app.state.agent.handle_event(value)
    if value.event_type != "PROVISIONAL_UNDERSTANDING_UPDATED":
        require_open_session(request, value.session_id)
        return await request.app.state.agent.handle_event(value)
    async with request.app.state.event_runtime.tick_lock:
        require_open_session(request, value.session_id)
        return await request.app.state.agent.handle_event(value)


def require_open_session(request: Request, session_id: str):
    rows = request.app.state.store.rows(
        "SELECT status FROM sessions WHERE id=?", (session_id,)
    )
    if not rows:
        raise HTTPException(404, "Session not found.")
    if rows[0]["status"] == "closed":
        raise HTTPException(409, "Session is closed.")
