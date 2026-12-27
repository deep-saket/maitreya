import asyncio
import base64
import io
import json
import math
import os
import time
import wave
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from voice_agent.architecture import registry
from voice_agent.backend import (
    agent_api,
    call_history,
    inspection_api,
    playground_readiness,
    prompt_api,
    research,
)
from voice_agent.backend.api_contracts import (
    PlaygroundInput,
    ReplayRequest,
    SettingsPatch,
    VoiceSessionOptions,
)
from voice_agent.backend.catalogue_api import catalogue_router
from voice_agent.backend.evaluation import evaluation_router
from voice_agent.backend.security import BodyLimitMiddleware, StudioAccess
from voice_agent.contracts import (
    CommittedUnderstandingState,
    EventEnvelope,
    ExecutionResult,
    Input,
    ModelCapabilities,
    ModelContext,
    NeuralContextReference,
    SemanticUnderstandingState,
    SessionRecord,
    Settings,
    StateMutation,
    TraceEvent,
)
from voice_agent.conversation import recent_dialogue
from voice_agent.core import FIXTURES, Engine
from voice_agent.events.runtime import EventRuntime
from voice_agent.foundation import FoundationGateway, GatewayError, validate_audio
from voice_agent.orchestration.graph import AgentCoordinator
from voice_agent.orchestration.registry import CapabilityRegistry
from voice_agent.plugins.audio_llm_research_demo import DemoPlugin
from voice_agent.plugins.audio_llm_research_demo.knowledge_repository import (
    KnowledgeRepository,
)
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.response.early import handoff_speech
from voice_agent.response.schemas import EarlyResponseContext, EarlySpeechCandidate
from voice_agent.storage import Store, now, redact, uid
from voice_agent.voice_preliminary import is_listener_instruction

ROOT = Path(__file__).resolve().parents[4]
load_dotenv(ROOT / ".env")
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
ACCESS_POLICY = StudioAccess(public_origin=os.getenv("STUDIO_PUBLIC_ORIGIN"))
ORIGINS = set(ACCESS_POLICY.origins)


@asynccontextmanager
async def lifespan(app):
    path = os.getenv("STUDIO_DB", str(ROOT / "studio.sqlite"))
    app.state.store = Store(path)
    research.initialize(app.state.store)
    call_history.initialize_calls(app.state.store)
    app.state.prompts = PromptRegistry(app.state.store)
    app.state.gateway = FoundationGateway(app.state.prompts)
    app.state.catalogue_repository = KnowledgeRepository(path + ".catalogue")
    app.state.catalogue_repository.import_seed()
    app.state.demo_plugin = DemoPlugin(
        app.state.catalogue_repository, enabled=settings().plugin_enabled
    )
    app.state.store.write(
        "CREATE TABLE IF NOT EXISTS capability_overrides(capability_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL)"
    )
    app.state.voice_sessions = {}
    app.state.voice_controllers = {}
    async with AsyncSqliteSaver.from_conn_string(path + ".checkpoints") as saver:
        await saver.setup()
        app.state.engine = Engine(app.state.store, app.state.gateway, saver)
        registry = CapabilityRegistry([app.state.demo_plugin])
        for override in app.state.store.rows("SELECT * FROM capability_overrides"):
            registry.set_capability_enabled(
                override["capability_id"], bool(override["enabled"])
            )
        app.state.agent = AgentCoordinator(
            app.state.store,
            app.state.gateway,
            app.state.prompts,
            registry,
            emit=app.state.engine.emit,
            get_settings=settings,
            checkpointer=saver,
            voice_handoff_capabilities={
                ("audio_llm_research_demo", "research.qa.retrieve"),
                ("audio_llm_research_demo", "research.paper.retrieve"),
            },
        )

        def capability_context(session_id, cfg):
            cap = registry.context()
            return {
                "capability_context": cap,
                "prompt_versions": {
                    p["prompt_id"]: p["active_version"]
                    for p in app.state.prompts.describe()
                },
                "conversation_context": app.state.agent.responses.context(session_id),
                "operational_context": {
                    "active_tasks": [
                        t.model_dump()
                        for t in app.state.agent.repository.list(session_id=session_id)[
                            :5
                        ]
                    ]
                },
            }

        app.state.engine.capability_context_provider = capability_context

        def input_started(session_id, revision):
            app.state.agent.invalidate_provisional(session_id)
            return app.state.agent.responses.cancel(session_id, turn_revision=revision)

        app.state.engine.on_input_started = input_started

        def voice_event(session_id, kind, state, revision):
            if kind in ("SPEECH_STARTED", "TURN_ABORTED", "VOICE_SESSION_CLOSED"):
                app.state.agent.voice_handoff.clear(session_id)
            if kind in (
                "SPEECH_STARTED",
                "TURN_FINISHED",
                "TURN_ABORTED",
                "VOICE_SESSION_CLOSED",
            ):
                app.state.agent.clear_voice_draft(session_id)
            if kind in (
                "TURN_FINISHED",
                "VOICE_SESSION_CLOSED",
            ):
                app.state.agent.invalidate_provisional(session_id)
            if kind in (
                "SPEECH_STARTED",
                "SPEECH_RESUMED",
                "REVISION_INVALIDATED",
                "TURN_ABORTED",
            ):
                app.state.agent.responses.cancel(session_id, state["turn_id"], revision)
                app.state.agent.invalidate_provisional(
                    session_id, state["turn_id"], revision
                )

        app.state.engine.on_voice_event = voice_event

        async def provisional(
            session_id,
            audio,
            revision,
            state,
            cfg,
            deployment_id,
            valid,
            silence,
            speech,
        ):
            agent = app.state.agent
            draft_id = state["draft_turn_id"]
            before = agent.voice_draft(session_id, draft_id)
            controller = app.state.voice_controllers.get(session_id)
            context = {
                "accepted_draft": before["objective"] if before else None,
                "previous_heard_fragment": before.get("heard_fragment")
                if before
                else None,
                "previous_handoff": agent.voice_handoff.status(session_id, draft_id),
                "recent_exchange": recent_dialogue(agent.responses.context(session_id)),
                "enabled_capabilities": [
                    d.capability_id
                    for d in agent.registry.definitions(enabled_only=True)[:8]
                ],
            }
            snapshot_boundary = {
                key: state[key]
                for key in (
                    "snapshot_input_start_ms",
                    "snapshot_input_end_ms",
                    "snapshot_input_mode",
                    "previous_processed_ms",
                )
                if key in state
            }
            if snapshot_boundary.get("snapshot_input_mode") == "delta":
                context["audio_slice"] = snapshot_boundary
            started = time.monotonic()
            model = await app.state.gateway.understand(
                Input(
                    audio=audio, deployment_id=deployment_id, boundary="automatic_turn"
                ),
                cfg,
                context,
                profile_override="module1_voice_proposal",
            )
            if not valid():
                return None
            proposal = redact(model["proposal"])
            if is_listener_instruction(proposal.get("objective") or ""):
                proposal = {
                    "operation": "no_change",
                    "objective": None,
                    "acknowledgment": None,
                }
            change = agent.apply_voice_proposal(
                session_id,
                draft_id,
                revision,
                state["audio_boundary_ms"],
                proposal,
                before["version"] if before else 0,
            )
            if change is None:
                return None
            after = change["after"]
            app.state.engine.emit(
                state,
                "voice-draft",
                "completed",
                {
                    "draft": change["before"],
                    "state_version": before["version"] if before else 0,
                },
                {
                    "draft": after,
                    "state_version": after["version"],
                    "proposal": proposal,
                    **snapshot_boundary,
                    "decision": change["applied"],
                    "turn_revision": revision,
                    "prompt": model.get("prompt"),
                    "model": model.get("model"),
                    "context_snapshot": context,
                    "gateway_request_id": model.get("gateway_request_id"),
                    "listener_clip_id": state.get("listener_clip_id"),
                },
                started,
                event_type="VOICE_DRAFT_PROPOSAL",
                module_id="module-2",
            )
            objective = after["objective"]
            semantic = {
                "intent": objective or "",
                "objectives": [objective] if objective else [],
                "understanding_status": "PROVISIONAL",
            }
            candidates = await agent.handle_event(
                {
                    "event_id": uid(),
                    "event_type": "PROVISIONAL_UNDERSTANDING_UPDATED",
                    "session_id": session_id,
                    "turn_id": state["turn_id"],
                    "request_id": state["request_id"],
                    "trace_id": state["trace_id"],
                    "turn_revision": revision,
                    "semantic": semantic,
                }
            )

            def report_handoff(event_type, details):
                controller = app.state.voice_controllers.get(session_id)
                if (
                    controller
                    and valid()
                    and event_type
                    in {
                        "VOICE_HANDOFF_STARTED",
                        "VOICE_HANDOFF_READY",
                        "VOICE_HANDOFF_SUPERSEDED",
                        "VOICE_HANDOFF_FAILED",
                    }
                ):
                    key = details.get("handoff_id") if details else None
                    if speech := handoff_speech(event_type, details):
                        controller.note_progress(
                            speech[0], revision, speech[1], speech[2], state
                        )
                    elif key:
                        controller.progress.discard(key)
                app.state.engine.emit(
                    state,
                    "voice-handoff",
                    "completed",
                    {},
                    {
                        "audio_boundary_ms": state["audio_boundary_ms"],
                        "draft_id": draft_id,
                        "turn_revision": revision,
                        **details,
                    },
                    started,
                    event_type=event_type,
                    module_id="module-2",
                )

            handoff = await agent.voice_handoff.prepare(
                session_id, after, candidates, valid, report_handoff
            )
            if controller and valid():
                planner = agent.responses.early
                response_context = planner.snapshot(
                    session_id,
                    draft_id=draft_id,
                    revision=revision,
                    chunk_id=f"{draft_id}:{revision}:{state['audio_boundary_ms']}",
                    audio_boundary_ms=state["audio_boundary_ms"],
                    objective=objective,
                    heard_fragment=proposal.get("heard_fragment"),
                    route_decisions=candidates.get("candidates", []),
                    handoff=agent.voice_handoff.preview(session_id, draft_id, revision),
                    configuration=cfg.model_dump(),
                )
                controller.prepare_early_response(planner, response_context, state)
            return {
                "semantic": semantic,
                "draft": after,
                "proposal": proposal,
                "candidates": candidates,
                "handoff": handoff,
            }

        app.state.engine.on_provisional = provisional
        app.state.event_runtime = EventRuntime(
            app.state.store, app.state.agent, settings
        )
        worker = asyncio.create_task(app.state.event_runtime.run())
        try:
            yield
        finally:
            app.state.event_runtime.closed = True
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            await app.state.event_runtime.close()
    app.state.catalogue_repository.close()
    app.state.store.db.close()


app = FastAPI(
    title="Maitreya Voice Agent Studio",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ORIGINS),
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def local_security(request: Request, call_next):
    host = request.url.hostname
    if not ACCESS_POLICY.allows_host(host, request.headers.get("host")):
        return JSONResponse({"detail": "Studio host denied."}, status_code=403)
    if request.method in ("POST", "PATCH", "DELETE") and request.headers.get(
        "origin"
    ) not in ORIGINS | {None}:
        return JSONResponse({"detail": "Origin denied."}, status_code=403)
    length = request.headers.get("content-length")
    if length:
        try:
            size = int(length)
        except ValueError:
            return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
        if size < 0:
            return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
        if size > 6 * 1024 * 1024:
            return JSONResponse({"detail": "Request exceeds 6 MiB."}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(GatewayError)
async def gateway_error(request, e):
    return JSONResponse({"detail": redact(str(e))}, status_code=503)


@app.exception_handler(ValueError)
async def value_error(request, e):
    return JSONResponse({"detail": redact(str(e))}, status_code=422)


def store():
    return app.state.store


def settings():
    rows = store().rows(
        "SELECT payload FROM configuration ORDER BY version DESC LIMIT 1"
    )
    return (
        Settings(**json.loads(rows[0]["payload"]))
        if rows
        else Settings(event_transport=os.getenv("STUDIO_EVENT_TRANSPORT", "redis"))
    )


@app.get("/docs", include_in_schema=False)
async def local_openapi():
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="Maitreya API",
        swagger_js_url="/vendor/swagger/swagger-ui-bundle.js",
        swagger_css_url="/vendor/swagger/swagger-ui.css",
        swagger_favicon_url="/vendor/swagger/favicon-32x32.png",
        swagger_ui_parameters={"validatorUrl": None},
    )


@app.get("/vendor/swagger/{asset}", include_in_schema=False)
async def swagger_asset(asset: str):
    if asset not in ("swagger-ui-bundle.js", "swagger-ui.css", "favicon-32x32.png"):
        raise HTTPException(404)
    path = ROOT / "voice_agent/frontend/node_modules/swagger-ui-dist" / asset
    if not path.is_file():
        raise HTTPException(
            503, "Install frontend dependencies for local API documentation."
        )
    return FileResponse(path)


@app.get("/api/v1/health")
async def health():
    store().rows("SELECT 1")
    return {
        "runtime": "available",
        "coordination": {
            "transport": settings().event_transport,
            "redis_connected": app.state.event_runtime.connected,
            "error": app.state.event_runtime.error,
        },
        "active_catalogue": app.state.catalogue_repository.metadata(),
        "active_prompts": {
            p["prompt_id"]: p["active_version"] for p in app.state.prompts.describe()
        },
        "task_counts": store().rows(
            "SELECT status,COUNT(*) n FROM task_records GROUP BY status"
        ),
        "sqlite": "available",
        "langgraph_checkpoints": "available",
        "microphone": "browser permission required",
        "incremental_processing": "unsupported",
        "cache_reuse": "unsupported",
        "context_provider": settings().context_provider,
        "active_voice_sessions": len(app.state.voice_sessions),
        "committed_turns": len(store().turns()),
        "aborted_turns": store().rows(
            "SELECT COUNT(*) AS count FROM traces WHERE status='aborted'"
        )[0]["count"],
        "trace_count": store().rows("SELECT COUNT(*) AS count FROM traces")[0]["count"],
        "inference_mode": "complete-turn",
        "assistant_speech": "optional Foundation TTS with browser PCM playback; runtime verification required",
    }


@app.get("/api/v1/models")
async def models():
    try:
        return {"models": await app.state.gateway.discover(), "error": None}
    except GatewayError as e:
        return {"models": [], "error": str(e)}


@app.post("/api/v1/models/diagnostics")
async def diagnostics():
    started = time.monotonic()
    result = await models()
    return {
        **result,
        "checked_at": now(),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "note": "Health and authenticated registry checks only. Run isolated inference to verify worker reachability; readiness alone is not verification.",
    }


@app.get("/api/v1/capabilities")
async def capabilities():
    return {
        "text": "implemented",
        "audio_upload": "implemented",
        "microphone": "manual complete-turn capture",
        "continuous_call": "experimental automatic acoustic endpointing and manual boundaries",
        "streaming_speech_adapter": "implemented; per-deployment verification is shown in model inventory",
        "tts": "implemented for published voice replies through pinned Foundation streaming_tts",
        "full_duplex": "not implemented",
        "incremental_prefill": "unsupported",
        "cache_reuse": "unsupported",
    }


@app.get("/api/v1/settings", response_model=Settings)
async def get_settings():
    return settings()


@app.patch("/api/v1/settings")
async def patch_settings(value: SettingsPatch):
    current = settings()
    if value.version != current.version:
        raise HTTPException(409, "Configuration changed; reload before saving.")
    updates = value.model_dump(exclude_unset=True)
    value = Settings.model_validate(
        {**current.model_dump(), **updates, "version": current.version + 1}
    )
    store().write(
        "INSERT INTO configuration VALUES(?,?)",
        (value.version, value.model_dump_json()),
    )
    app.state.agent.registry.set_enabled(
        app.state.demo_plugin.plugin_id, value.plugin_enabled
    )
    return {
        "settings": value,
        "application": "New requests only; in-flight requests retain their configuration snapshot.",
    }


@app.post("/api/v1/sessions", response_model=SessionRecord)
async def new_session():
    return store().session()


@app.get("/api/v1/sessions", response_model=list[SessionRecord])
async def sessions():
    return store().rows("SELECT * FROM sessions ORDER BY created_at DESC")


@app.get("/api/v1/sessions/{session_id}")
async def session(session_id: str):
    rows = store().rows("SELECT * FROM sessions WHERE id=?", (session_id,))
    if not rows:
        raise HTTPException(404, "Session not found")
    return {**rows[0], "turns": store().turns(session_id)}


@app.post("/api/v1/sessions/{session_id}/stop")
async def stop_session(session_id: str):
    await session(session_id)
    store().write("UPDATE sessions SET status='closed' WHERE id=?", (session_id,))
    return {
        "status": "closed",
        "effect": "Any uncommitted inference is invalidated at commitment.",
    }


@app.post("/api/v1/sessions/{session_id}/input/text", response_model=ExecutionResult)
async def text_input(session_id: str, item: Input):
    await session(session_id)
    if not item.text or not item.text.strip() or item.audio:
        raise ValueError("Nonempty text only.")
    return await app.state.engine.execute(session_id, item, settings())


@app.post("/api/v1/sessions/{session_id}/input/audio", response_model=ExecutionResult)
async def audio_input(session_id: str, item: Input):
    await session(session_id)
    if not item.audio:
        raise ValueError("PCM WAV is required.")
    _, duration = validate_audio(item.audio)
    if duration > settings().max_audio_seconds:
        raise ValueError("Audio exceeds configured turn duration.")
    return await app.state.engine.execute(session_id, item, settings())


@app.get("/api/v1/turns")
async def turns():
    return store().turns()


@app.get("/api/v1/sessions/{session_id}/turns")
async def session_turns(session_id: str):
    return store().turns(session_id)


@app.get("/api/v1/turns/{turn_id}/state")
async def turn_state(turn_id: str):
    rows = [t for t in store().turns() if t["turn_id"] == turn_id]
    if not rows:
        raise HTTPException(404, "Turn not found")
    return rows[0]


@app.get("/api/v1/traces")
async def traces():
    result = []
    for row in store().rows("SELECT * FROM traces ORDER BY created_at DESC LIMIT 500"):
        row["input"] = json.loads(row.pop("input_json"))
        row["configuration"] = json.loads(row.pop("settings_json"))
        result.append(row)
    return result


@app.get("/api/v1/traces/{trace_id}")
async def trace(trace_id: str):
    rows = store().rows("SELECT * FROM traces WHERE id=?", (trace_id,))
    if not rows:
        raise HTTPException(404, "Trace not found")
    return {"trace": rows[0], "events": store().events(trace_id)}


@app.get("/api/v1/traces/{trace_id}/events")
async def events(trace_id: str, after: int = Query(default=0, ge=0)):
    return store().events(trace_id, after=after)


@app.get("/api/v1/traces/{trace_id}/export")
async def export_trace(trace_id: str):
    return redact(await trace(trace_id))


@app.post("/api/v1/replay")
async def replay(payload: ReplayRequest):
    rows = store().rows("SELECT * FROM traces WHERE id=?", (payload.trace_id,))
    if not rows:
        raise HTTPException(404, "Trace not found")
    item = json.loads(rows[0]["input_json"])
    if not item.pop("replay_available", False):
        raise HTTPException(
            409, "Audio was not retained. Re-upload the original fixture."
        )
    if payload.mode != "rerun":
        return {
            "mode": "recorded trace playback",
            "events": store().events(rows[0]["id"]),
        }
    return await app.state.engine.execute(
        store().session()["id"], Input(**item), settings()
    )


@app.get("/api/v1/state")
async def state():
    return {
        "capability_candidates": app.state.agent.provisional,
        "voice_drafts": app.state.agent.voice_drafts,
        "tasks": [t.model_dump() for t in app.state.agent.repository.list()],
        "responses": [r.model_dump() for r in app.state.agent.responses.list()],
        "capability_context": app.state.agent.registry.context(),
        "voice_sessions": [
            {
                "session_id": id,
                "owner": "VoiceController",
                "persistence": "ephemeral",
                "turn_revision": controller.revision,
                "speech_activity": controller.speech,
                "silence_seconds": controller.silence_seconds,
                "active_audio_seconds": len(controller.active) / 32000,
                "queued_frames": controller.queue.qsize(),
                "received_audio_watermark": controller.received_bytes // 2,
                "analyzed_audio_watermark": controller.analyzed_bytes // 2,
                "in_flight": bool(controller.pending and not controller.pending.done()),
                "configuration_version": controller.configuration.version,
            }
            for id, controller in app.state.voice_controllers.items()
        ],
        "committed_turns": store().turns(),
        "sessions": await sessions(),
        "outbox": store().rows("SELECT event_id,turn_id,status FROM outbox"),
        "context": {
            "provider": settings().context_provider,
            "snapshot": FIXTURES["travel"]
            if settings().context_provider == "fixture"
            else {
                "version": "empty-v1",
                "conversation_history": [],
                "thread_state": {},
                "active_tasks": [],
                "pending_approvals": [],
                "user_preferences": {},
                "personal_memory": {},
            },
        },
        "ownership_document": "state-ownership",
        "neural_runtime": {
            "cache_reuse": "unsupported",
            "incremental_prefill": "unsupported",
        },
        "checkpoint_threads": "One isolated thread per turn; linked by session_id. Checkpoints exclude raw audio.",
    }


@app.get("/api/v1/architecture")
async def architecture(
    level: Literal["system", "module-1", "module-2", "module-3"] = "system",
):
    return registry(level)


@app.get("/api/v1/graphs/{graph_id}")
async def graph(graph_id: str):
    if graph_id == "orchestration":
        g = app.state.agent.graph.get_graph()
        return {
            "id": graph_id,
            "kind": "actual LangGraph",
            "nodes": [{"id": str(id), "label": str(id)} for id in g.nodes],
            "edges": [
                {
                    "source": e.source,
                    "target": e.target,
                    "conditional": e.conditional,
                    "label": str(e.data or ""),
                }
                for e in g.edges
            ],
        }
    if graph_id != "understanding":
        raise HTTPException(404)
    return app.state.engine.export_graph()


@app.get("/api/v1/context/fixtures")
async def fixtures():
    return FIXTURES


@app.post("/api/v1/playground/understanding")
async def understanding(item: PlaygroundInput):
    isolated = settings().model_copy(deep=True)
    isolated.context_provider = item.context_provider
    isolated.fixture_id = item.fixture_id
    if item.temperature is not None:
        isolated.temperature = item.temperature
    if item.max_tokens is not None:
        isolated.max_tokens = item.max_tokens
    context = (
        FIXTURES[item.fixture_id]
        if item.context_provider == "fixture"
        else ModelContext(version="empty-v1").model_dump()
    )
    core_item = Input.model_validate(
        item.model_dump(
            exclude={"context_provider", "fixture_id", "temperature", "max_tokens"}
        )
    )
    if bool(core_item.text and core_item.text.strip()) == bool(core_item.audio):
        raise ValueError("Provide exactly one nonempty text or PCM WAV input.")
    return await app.state.gateway.understand(core_item, isolated, context)


@app.post("/api/v1/playground/text")
async def text_playground(item: PlaygroundInput):
    if not item.text or item.audio:
        raise ValueError("The text adapter accepts text only.")
    cfg = settings()
    prompt = app.state.prompts.compose(
        "general_conversation", context={"provider": item.context_provider}
    )
    return await app.state.gateway.text(
        prompt["messages"] + [{"role": "user", "content": item.text}],
        item.deployment_id,
        cfg,
    )


@app.post("/api/v1/playground/{capability}")
async def speech_test(capability: str, item: Input):
    if capability not in ("vad", "turn_completion", "turn_projection"):
        raise HTTPException(404)
    return await app.state.gateway.speech(item, capability)


@app.get("/api/v1/evaluations")
async def evaluations():
    return [
        json.loads(r["payload"])
        for r in store().rows("SELECT payload FROM evaluations")
    ]


@app.get("/api/v1/documentation")
async def documents():
    return [
        {
            "id": str(p.relative_to(ROOT / "docs")).removesuffix(".md"),
            "title": p.stem.replace("-", " ").title(),
        }
        for p in sorted((ROOT / "docs").rglob("*.md"))
    ]


@app.get("/api/v1/documentation/{document_id:path}")
async def document(document_id: str):
    files = {
        str(p.relative_to(ROOT / "docs")).removesuffix(".md"): p
        for p in (ROOT / "docs").rglob("*.md")
    }
    if document_id not in files:
        raise HTTPException(404)
    return {"id": document_id, "markdown": files[document_id].read_text()}


@app.get("/api/v1/contracts")
async def contracts():
    return {
        cls.__name__: cls.model_json_schema()
        for cls in (
            Input,
            Settings,
            SemanticUnderstandingState,
            TraceEvent,
            CommittedUnderstandingState,
            ModelContext,
            ModelCapabilities,
            NeuralContextReference,
            StateMutation,
            EventEnvelope,
            EarlyResponseContext,
            EarlySpeechCandidate,
            VoiceSessionOptions,
            ExecutionResult,
        )
    }


@app.websocket("/api/v1/ws/telemetry")
async def telemetry(ws: WebSocket):
    if (
        not ACCESS_POLICY.allows_host(ws.url.hostname, ws.headers.get("host"))
        or ws.headers.get("origin") not in ORIGINS
    ):
        return await ws.close(code=1008)
    await ws.accept()
    try:
        after = int(ws.query_params.get("after", 0))
        if after < 0:
            raise ValueError
    except ValueError:
        return await ws.close(code=1008, reason="Invalid telemetry cursor")
    try:
        bounds = store().rows(
            "SELECT MIN(seq) AS earliest, MAX(seq) AS latest FROM events"
        )[0]
        latest = bounds["latest"] or 0
        reset_required = after > latest
        await ws.send_json(
            {
                "type": "snapshot",
                "schema_version": 1,
                "sessions": await sessions(),
                "latest_sequence": latest,
                "earliest_sequence": bounds["earliest"] or 0,
                "reset_required": reset_required,
            }
        )
        if reset_required:
            after = 0
        while True:
            batch = store().events(after=after)
            for event in batch:
                await ws.send_json(
                    EventEnvelope(
                        event=TraceEvent.model_validate(event),
                        sequence=event["sequence"],
                    ).model_dump()
                )
                after = event["sequence"]
            try:
                message = await asyncio.wait_for(ws.receive_json(), 0.2)
                if message.get("type") == "resync":
                    after = max(0, int(message.get("after", 0)))
            except TimeoutError:
                pass
    except (WebSocketDisconnect, RuntimeError):
        pass


@app.websocket("/api/v1/ws/audio/{session_id}")
async def audio_socket(ws: WebSocket, session_id: str):
    if (
        not ACCESS_POLICY.allows_host(ws.url.hostname, ws.headers.get("host"))
        or ws.headers.get("origin") not in ORIGINS
    ):
        return await ws.close(code=1008)
    await ws.accept()
    frames = bytearray()
    sequence = 0
    try:
        await session(session_id)
        await ws.send_json(
            {
                "type": "ready",
                "schema_version": 1,
                "format": "pcm16le",
                "sample_rate": 16000,
                "max_seconds": 30,
                "automatic_endpointing": False,
            }
        )
        while True:
            message = await ws.receive_json()
            kind = message.get("type")
            if kind == "frame":
                if message.get("sequence") != sequence:
                    raise ValueError(
                        "Audio sequence gap or duplicate; abort and restart capture."
                    )
                chunk = base64.b64decode(message.get("data", ""), validate=True)
                if (
                    len(chunk) > 16000
                    or len(chunk) % 2
                    or len(frames) + len(chunk) > 960000
                ):
                    raise ValueError("Invalid frame or turn exceeds 30 seconds.")
                frames.extend(chunk)
                sequence += 1
            elif kind == "cancel":
                frames.clear()
                sequence = 0
            elif kind == "end_input":
                if not frames:
                    raise ValueError("Empty audio turn.")
                b = io.BytesIO()
                with wave.open(b, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(16000)
                    w.writeframes(frames)
                item = Input(
                    audio="data:audio/wav;base64,"
                    + base64.b64encode(b.getvalue()).decode(),
                    boundary="manual_stop",
                    deployment_id=message.get("deployment_id"),
                )
                frames.clear()
                sequence = 0
                result = await app.state.engine.execute(session_id, item, settings())
                await ws.send_json({"type": "result", **result})
            else:
                raise ValueError("Unknown audio protocol message.")
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as e:  # noqa: BLE001 — transport/graph boundary records unexpected failures
        await ws.send_json({"type": "error", "message": redact(str(e))})
        await ws.close(code=1008)
    finally:
        frames.clear()  # Disconnect never commits incomplete audio.


@app.websocket("/api/v1/ws/voice/{session_id}")
async def continuous_voice(ws: WebSocket, session_id: str):
    from contextlib import suppress

    from voice_agent.voice import VoiceController
    from voice_agent.voice_speaker import VoiceSpeaker

    if (
        not ACCESS_POLICY.allows_host(ws.url.hostname, ws.headers.get("host"))
        or ws.headers.get("origin") not in ORIGINS
    ):
        return await ws.close(code=1008)
    await ws.accept()
    controller = None
    speaker = None
    worker = None
    sequence = 0
    last_timestamp = -1
    recording = None
    archived = False
    received_pcm_bytes = 0
    recording_status = "interrupted"
    try:
        existing = await session(session_id)
        if existing["status"] == "closed":
            raise ValueError("Session is closed.")
        first = await asyncio.wait_for(ws.receive_json(), 10)
        if first.get("type") != "start":
            raise ValueError("Expected start message.")
        for field, capability, modalities in [
            ("vad_id", "voice_activity_detection", ["audio"]),
            ("turn_id", "turn_completion", ["audio"]),
            ("understanding_id", "chat", ["text", "audio"]),
        ]:
            if not first.get(field):
                raise ValueError(
                    "Select exact VAD, turn and understanding deployments."
                )
            await app.state.gateway.select(first[field], modalities, capability)
        if session_id in app.state.voice_sessions:
            raise ValueError("This session already has an active voice connection.")
        options = VoiceSessionOptions.model_validate(
            {
                key: first[key]
                for key in VoiceSessionOptions.model_fields
                if key in first
            }
        )
        retain_audio = options.retain_call
        call_settings = settings()
        progressive = (
            options.progressive_replies
            if options.progressive_replies is not None
            else call_settings.partial_understanding_enabled
            or options.archive_call
            or retain_audio
        )
        snapshot_input_mode = options.snapshot_input_mode or (
            "delta" if progressive else "cumulative"
        )
        if retain_audio or options.archive_call:
            if store().rows(
                "SELECT id FROM traces WHERE session_id=? LIMIT 1", (session_id,)
            ):
                raise ValueError("A saved call requires a new conversation session.")
            call_history.start_recording(store(), session_id)
            archived = True
            if retain_audio:
                recording = bytearray()
        app.state.voice_sessions[session_id] = ws
        speaker = (
            VoiceSpeaker(app.state.engine, app.state.gateway, ws.send_json)
            if options.speak_replies
            else None
        )
        controller = VoiceController(
            app.state.engine,
            app.state.gateway,
            session_id,
            Settings.model_validate(
                {
                    **call_settings.model_dump(),
                    "partial_understanding_enabled": progressive,
                    "partial_understanding_interval_seconds": 2.0
                    if progressive
                    else call_settings.partial_understanding_interval_seconds,
                    "partial_understanding_min_audio_seconds": 1.0
                    if progressive
                    else call_settings.partial_understanding_min_audio_seconds,
                }
            ),
            first["vad_id"],
            first["turn_id"],
            first["understanding_id"],
            ws.send_json,
            speaker=speaker,
            snapshot_input_mode=snapshot_input_mode,
            listener_recorder=call_history.listener_recorder(store(), session_id)
            if recording is not None
            else None,
        )
        app.state.voice_controllers[session_id] = controller
        if speaker:
            speaker.prewarm()
        worker = asyncio.create_task(controller.run())
        await ws.send_json(
            {
                "type": "ready",
                "schema_version": 1,
                "format": "pcm16le",
                "progressive_replies": progressive,
                "partial_interval_seconds": controller.configuration.partial_understanding_interval_seconds,
                "sample_rate": 16000,
                "frame_ms": 40,
                "automatic_endpointing": True,
            }
        )
        while True:
            receive = asyncio.create_task(ws.receive_json())
            done, _ = await asyncio.wait(
                {receive, worker}, return_when=asyncio.FIRST_COMPLETED
            )
            if worker in done:
                receive.cancel()
                with suppress(asyncio.CancelledError):
                    await receive
                await worker
                break
            message = receive.result()
            if message.get("type") == "frame":
                timestamp = message.get("timestamp_ms")
                if (
                    message.get("sequence") != sequence
                    or isinstance(timestamp, bool)
                    or not isinstance(timestamp, (int, float))
                    or not math.isfinite(timestamp)
                    or timestamp <= last_timestamp
                ):
                    raise ValueError("Invalid audio ordering; session aborted.")
                chunk = base64.b64decode(message.get("data", ""), validate=True)
                if len(chunk) != 1280:
                    raise ValueError("Use 40 ms / 1280-byte PCM16 frames.")
                sequence += 1
                last_timestamp = timestamp
                if recording is not None:
                    if len(recording) + len(chunk) > call_history.MAX_CALL_PCM_BYTES:
                        recording_status = "recording_limit"
                        await controller.event(
                            "CALL_RECORDING_LIMIT",
                            {"reason": "20-minute recording limit"},
                        )
                        break
                    recording.extend(chunk)
                received_pcm_bytes += len(chunk)
                controller.enqueue(chunk)
            elif message.get("type") == "assistant_playback_timing":
                playback_id = message.get("playback_id")
                delay = message.get("schedule_delay_ms")
                if (
                    speaker
                    and isinstance(playback_id, str)
                    and len(playback_id) <= 64
                    and type(delay) in {int, float}
                    and 0 <= delay <= 30000
                ):
                    speaker.browser_scheduled(playback_id, delay)
            elif message.get("type") == "assistant_playback_progress":
                playback_id = message.get("playback_id")
                played = message.get("played_ms")
                queued = message.get("queued_ms")
                status = message.get("status")
                if (
                    speaker
                    and isinstance(playback_id, str)
                    and len(playback_id) <= 64
                    and type(played) is int
                    and type(queued) is int
                    and 0 <= played + queued <= 600000
                    and played >= 0
                    and queued >= 0
                    and status in ("completed", "interrupted")
                    and (status != "completed" or queued == 0)
                ):
                    speaker.browser_progress(playback_id, played, queued, status)
            elif message.get("type") == "simulated_playback":
                controller.playback_simulated = message.get("active") is True
                await controller.event(
                    "SIMULATED_PLAYBACK_CHANGED",
                    {"simulation": True, "active": controller.playback_simulated},
                )
            elif message.get("type") == "end":
                recording_status = "completed"
                break
            else:
                raise ValueError("Unknown voice protocol message.")
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001 — transport/graph boundary records unexpected failures
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.send_json({"type": "error", "message": redact(str(e))})
    finally:
        if speaker:
            await speaker.close()
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await worker
        if controller:
            await controller.close()
        if archived:
            call_history.finish_recording(
                store(),
                session_id,
                recording,
                recording_status,
                duration_ms=received_pcm_bytes // 32,
            )
        if recording is not None:
            recording.clear()
        if app.state.voice_controllers.get(session_id) is controller:
            app.state.voice_controllers.pop(session_id, None)
        if app.state.voice_sessions.get(session_id) is ws:
            app.state.voice_sessions.pop(session_id, None)
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.close()


app.include_router(call_history.router)
app.include_router(prompt_api.router)
app.include_router(inspection_api.router)
app.include_router(agent_api.router)
app.include_router(playground_readiness.router)
app.include_router(catalogue_router)
app.include_router(research.router)
app.include_router(evaluation_router(store, lambda: app.state.engine, settings))

DIST = ROOT / "voice_agent/frontend/dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="studio")
