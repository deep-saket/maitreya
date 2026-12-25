"""Cancellation must remain responsive while delivery owns its work lock."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from voice_agent.backend.agent_api import router
from voice_agent.storage import Store


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["/responses/cancel", "/understanding/events"])
async def test_cancellation_bypasses_busy_delivery_lock(endpoint):
    store = Store(":memory:")
    session_id = store.session()["id"]
    calls = []

    def cancel(*args):
        calls.append(args)
        return {"cancelled_generations": 1}

    async def handle_event(event):
        return cancel(event.session_id, event.turn_id, event.turn_revision)

    app = FastAPI()
    app.state.store = store
    app.state.event_runtime = SimpleNamespace(tick_lock=asyncio.Lock())
    app.state.agent = SimpleNamespace(
        responses=SimpleNamespace(cancel=cancel), handle_event=handle_event
    )
    app.include_router(router)
    value = {"session_id": session_id, "turn_id": "voice-turn", "turn_revision": 2}
    if endpoint.endswith("events"):
        value.update(
            event_id="interrupt-1", event_type="INTERRUPTION", request_id="request-1"
        )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            async with app.state.event_runtime.tick_lock:
                response = await asyncio.wait_for(
                    client.post("/api/v1" + endpoint, json=value), timeout=0.5
                )
            assert response.status_code == 200
            assert response.json()["cancelled_generations"] == 1
            assert calls == [(session_id, "voice-turn", 2)]
    finally:
        store.db.close()
