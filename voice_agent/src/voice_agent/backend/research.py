"""Allowlisted source/checkpoint inspection and explicit retained evaluation fixtures."""

import base64
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field
from voice_agent.architecture import registry
from voice_agent.contracts import Contract, Input
from voice_agent.foundation import validate_audio
from voice_agent.storage import now, redact, uid

router = APIRouter(prefix="/api/v1")
ROOT = Path(__file__).resolve().parents[4]


def initialize(store):
    store.db.executescript("""
    CREATE TABLE IF NOT EXISTS research_schema(version INTEGER PRIMARY KEY);
    INSERT OR IGNORE INTO research_schema VALUES(1);
    CREATE TABLE IF NOT EXISTS audio_fixtures(
        id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
        duration REAL NOT NULL, audio BLOB NOT NULL, approval TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS fixture_runs(
        trace_id TEXT PRIMARY KEY REFERENCES traces(id), fixture_id TEXT REFERENCES audio_fixtures(id)
    );
    """)
    store.db.commit()


class FixtureUpload(Contract):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    audio: str = Field(max_length=5600000)
    approved: Literal[True]


class FixtureRun(Contract):
    deployment_id: str | None = None


@router.get("/audio-fixtures")
async def fixtures(request: Request):
    return request.app.state.store.rows(
        "SELECT id,name,created_at,duration,approval FROM audio_fixtures ORDER BY created_at DESC"
    )


@router.post("/audio-fixtures")
async def upload_fixture(value: FixtureUpload, request: Request):
    data, duration = validate_audio(value.audio)
    store = request.app.state.store
    bounds = store.rows(
        "SELECT COUNT(*) AS count, COALESCE(SUM(LENGTH(audio)),0) AS size FROM audio_fixtures"
    )[0]
    if bounds["count"] >= 50 or bounds["size"] + len(data) > 100 * 1024 * 1024:
        raise HTTPException(
            409, "Evaluation fixture store is limited to 50 files / 100 MiB."
        )
    id = uid()
    created = now()
    approval = "User explicitly approved retention of this evaluation fixture."
    store.write(
        "INSERT INTO audio_fixtures VALUES(?,?,?,?,?,?)",
        (id, value.name.strip(), created, duration, data, approval),
    )
    return {
        "id": id,
        "name": value.name.strip(),
        "created_at": created,
        "duration": duration,
        "approval": approval,
        "retained": True,
    }


@router.get("/audio-fixtures/{fixture_id}/audio")
async def fixture_audio(fixture_id: str, request: Request):
    rows = request.app.state.store.rows(
        "SELECT audio FROM audio_fixtures WHERE id=?", (fixture_id,)
    )
    if not rows:
        raise HTTPException(404, "Evaluation fixture not found.")
    return Response(
        content=rows[0]["audio"],
        media_type="audio/wav",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'inline; filename="evaluation-fixture.wav"',
        },
    )


@router.post("/audio-fixtures/{fixture_id}/runs")
async def run_fixture(fixture_id: str, value: FixtureRun, request: Request):
    store = request.app.state.store
    rows = store.rows("SELECT audio FROM audio_fixtures WHERE id=?", (fixture_id,))
    if not rows:
        raise HTTPException(404, "Evaluation fixture not found.")
    from voice_agent.backend.app import settings

    snapshot = settings().model_copy(deep=True)
    item = Input(
        audio="data:audio/wav;base64," + base64.b64encode(rows[0]["audio"]).decode(),
        boundary="upload",
        deployment_id=value.deployment_id,
    )
    result = await request.app.state.engine.execute(
        store.session()["id"], item, snapshot
    )
    store.write(
        "INSERT INTO fixture_runs VALUES(?,?)", (result["trace_id"], fixture_id)
    )
    return {
        **result,
        "fixture_id": fixture_id,
        "mode": "new execution using retained evaluation fixture",
    }


@router.get("/traces/{trace_id}/checkpoints")
async def checkpoints(trace_id: str, request: Request):
    store = request.app.state.store
    if not store.rows("SELECT id FROM traces WHERE id=?", (trace_id,)):
        raise HTTPException(404, "Trace not found.")
    events = store.events(trace_id)
    if not events:
        return {"thread_id": None, "checkpoints": []}
    thread_id = events[0]["turn_id"]
    result = []
    config = {"configurable": {"thread_id": thread_id}}
    async for snapshot in request.app.state.engine.graph.aget_state_history(
        config, limit=50
    ):
        result.append(
            {
                "checkpoint_id": snapshot.config["configurable"].get("checkpoint_id"),
                "created_at": snapshot.created_at,
                "next": list(snapshot.next),
                "state": redact(snapshot.values),
                "metadata": redact(snapshot.metadata),
            }
        )
    return {"thread_id": thread_id, "checkpoints": result, "limit": 50}


@router.get("/source/{component_id}")
async def source(component_id: str):
    components = [
        n
        for level in ("system", "module-1", "module-2", "module-3")
        for n in registry(level)["nodes"]
    ]
    matches = [n for n in components if n["id"] == component_id]
    if not matches:
        raise HTTPException(404, "Component not found.")
    source = matches[-1]["source"]
    # Paths come exclusively from our version-controlled registry, never user input.
    allowed = {n["source"] for n in components}
    path = (ROOT / source).resolve()
    if (
        source not in allowed
        or not path.is_relative_to(ROOT)
        or not path.is_file()
        or path.suffix not in (".py", ".md", ".ts", ".tsx", ".js")
    ):
        raise HTTPException(404, "Source unavailable.")
    return {"component_id": component_id, "path": source, "content": path.read_text()}
