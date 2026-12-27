import json

import pytest
from fastapi.testclient import TestClient
from test_core import FixtureGateway, audio_url
from voice_agent.backend.app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "api.sqlite"))
    with TestClient(app) as c:
        app.state.gateway = FixtureGateway()
        app.state.engine.gateway = app.state.gateway
        yield c


def test_health_real_storage_and_graph(client):
    assert client.get("/api/v1/health").json()["committed_turns"] == 0
    assert (
        client.get("/api/v1/graphs/understanding").json()["kind"] == "actual LangGraph"
    )
    assert client.get("/api/v1/evaluations").json() == []


def test_text_trace_replay_and_isolation(client):
    sid = client.post("/api/v1/sessions").json()["id"]
    result = client.post(
        f"/api/v1/sessions/{sid}/input/text", json={"text": "travel"}
    ).json()
    assert result["turn"]
    trace = client.get("/api/v1/traces/" + result["trace_id"]).json()
    assert sum(e["event_type"] == "TURN_COMMITTED" for e in trace["events"]) == 1
    replay = client.post(
        "/api/v1/replay", json={"trace_id": result["trace_id"], "mode": "rerun"}
    ).json()
    assert (
        replay["request_id"] != result["request_id"]
        and replay["trace_id"] != result["trace_id"]
    )
    assert replay["turn"]["session_id"] != sid
    count = len(client.get("/api/v1/turns").json())
    assert (
        client.post(
            "/api/v1/playground/understanding", json={"text": "isolated"}
        ).status_code
        == 200
    )
    assert len(client.get("/api/v1/turns").json()) == count


def test_config_version_conflict(client):
    cfg = client.get("/api/v1/settings").json()
    assert (
        client.patch(
            "/api/v1/settings", json={**cfg, "context_provider": "fixture"}
        ).status_code
        == 200
    )
    assert client.patch("/api/v1/settings", json=cfg).status_code == 409
    assert (
        client.patch(
            "/api/v1/settings", json={**cfg, "raw_audio_retention": True}
        ).status_code
        == 422
    )


def test_audio_no_replay_and_no_retention(client):
    sid = client.post("/api/v1/sessions").json()["id"]
    result = client.post(
        f"/api/v1/sessions/{sid}/input/audio",
        json={"audio": audio_url(), "boundary": "upload"},
    ).json()
    assert result["turn"]["input_mode"] == "audio"
    assert (
        client.post(
            "/api/v1/replay", json={"trace_id": result["trace_id"], "mode": "rerun"}
        ).status_code
        == 409
    )
    assert "data:audio" not in json.dumps(client.get("/api/v1/state").json())


def test_origin_host_and_documentation(client):
    assert (
        client.post(
            "/api/v1/sessions", headers={"Origin": "https://attacker.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/health", headers={"Host": "attacker.invalid"}).status_code
        == 403
    )
    assert client.get("/api/v1/documentation/development-guide").status_code == 200
    assert client.get("/api/v1/documentation/missing").status_code == 404


def test_ws_origin_and_disconnect_no_commit(client):
    sid = client.post("/api/v1/sessions").json()["id"]
    with client.websocket_connect(
        "/api/v1/ws/audio/" + sid, headers={"Origin": "http://localhost:5173"}
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "frame", "sequence": 0, "data": "AAA="})
    assert client.get("/api/v1/turns").json() == []


def test_telemetry_resume(client):
    sid = client.post("/api/v1/sessions").json()["id"]
    client.post(f"/api/v1/sessions/{sid}/input/text", json={"text": "test"})
    with client.websocket_connect(
        "/api/v1/ws/telemetry?after=1", headers={"Origin": "http://localhost:5173"}
    ) as ws:
        assert ws.receive_json()["type"] == "snapshot"
        event = ws.receive_json()["event"]
        assert event["sequence"] == 2


def test_partial_settings_preserve_other_values(client):
    original = client.get("/api/v1/settings").json()
    original["timeout_seconds"] = 42
    first = client.patch("/api/v1/settings", json=original).json()["settings"]
    second = client.patch(
        "/api/v1/settings",
        json={"version": first["version"], "context_provider": "fixture"},
    ).json()["settings"]
    assert second["timeout_seconds"] == 42 and second["context_provider"] == "fixture"
    assert (
        client.patch("/api/v1/settings", json={"temperature": 0.2}).status_code == 422
    )


def test_isolated_context_never_mutates_live_settings(client):
    class ContextGateway(FixtureGateway):
        async def understand(self, item, settings, context):
            assert settings.context_provider == "fixture"
            assert context["version"] == "travel-v1"
            return await super().understand(item, settings, context)

    app.state.gateway = ContextGateway()
    before = client.get("/api/v1/settings").json()
    assert (
        client.post(
            "/api/v1/playground/understanding",
            json={"text": "test", "context_provider": "fixture"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/settings").json() == before
    assert client.get("/api/v1/turns").json() == []


def test_retained_fixture_requires_explicit_approval_and_new_runs(client):
    value = {"name": "Synthetic silence fixture", "audio": audio_url()}
    assert client.post("/api/v1/audio-fixtures", json=value).status_code == 422
    saved = client.post(
        "/api/v1/audio-fixtures", json={**value, "approved": True}
    ).json()
    assert client.get("/api/v1/audio-fixtures").json()[0]["id"] == saved["id"]
    audio = client.get("/api/v1/audio-fixtures/" + saved["id"] + "/audio")
    assert audio.headers["content-type"] == "audio/wav" and audio.content.startswith(
        b"RIFF"
    )
    first = client.post(
        "/api/v1/audio-fixtures/" + saved["id"] + "/runs", json={}
    ).json()
    second = client.post(
        "/api/v1/audio-fixtures/" + saved["id"] + "/runs", json={}
    ).json()
    assert first["turn"] and second["turn"]
    assert first["trace_id"] != second["trace_id"]
    assert not first["turn"][
        "audio_retained"
    ]  # input storage stays off; approved fixture store is separate
    assert client.get("/api/v1/audio-fixtures/missing/audio").status_code == 404


def test_checkpoint_and_allowlisted_source_inspection(client):
    sid = client.post("/api/v1/sessions").json()["id"]
    out = client.post(
        f"/api/v1/sessions/{sid}/input/text", json={"text": "test"}
    ).json()
    snapshots = client.get("/api/v1/traces/" + out["trace_id"] + "/checkpoints").json()
    assert snapshots["checkpoints"] and snapshots["thread_id"] == out["turn"]["turn_id"]
    assert (
        snapshots["checkpoints"][0]["state"]["committed"]["turn_id"]
        == out["turn"]["turn_id"]
    )
    assert client.get("/api/v1/source/infer").json()["path"].endswith("core.py")
    assert client.get("/api/v1/source/.env").status_code == 404
    assert client.get("/api/v1/architecture?level=arbitrary").status_code == 422


def test_reconnect_snapshot_signals_cursor_reset(client):
    with client.websocket_connect(
        "/api/v1/ws/telemetry?after=999", headers={"Origin": "http://localhost:5173"}
    ) as ws:
        snapshot = ws.receive_json()
        assert snapshot["reset_required"] and snapshot["latest_sequence"] == 0


def test_local_api_docs_are_offline(client):
    html = client.get("/docs").text
    assert "cdn.jsdelivr" not in html and "/vendor/swagger/swagger-ui-bundle.js" in html
    assert client.get("/vendor/swagger/swagger-ui.css").status_code == 200


def test_chunked_request_body_is_bounded(client):
    result = client.post(
        "/api/v1/sessions/missing/input/text",
        content=iter([b'{"text":"', b"x" * (6 * 1024 * 1024), b'"}']),
        headers={"Content-Type": "application/json"},
    )
    assert result.status_code == 413


def test_prompt_version_api_isolation_and_inspection_boundaries(client):
    before = client.get("/api/v1/settings").json()
    profiles = client.get("/api/v1/prompts").json()
    assert "module1_live_final" in {p["prompt_id"] for p in profiles}
    assert "module1_voice_proposal" in {profile["prompt_id"] for profile in profiles}
    initial = client.get("/api/v1/prompts/general_conversation").json()
    draft = client.post(
        "/api/v1/prompts/general_conversation/versions",
        json={
            "template": "Short answer. Context: {{context}}",
            "change_description": "API test",
        },
    ).json()
    assert client.get("/api/v1/prompts/general_conversation").json() == initial
    preview = client.post(
        "/api/v1/prompts/general_conversation/preview",
        json={"version": draft["version"], "variables": {"context": "test context"}},
    ).json()
    assert "test context" in preview["rendered"]
    for version in (draft["version"], initial["version"]):
        assert (
            client.post(
                "/api/v1/prompts/general_conversation/activate",
                json={"version": version},
            ).status_code
            == 200
        )
    assert client.get("/api/v1/settings").json() == before
    assert client.get("/api/v1/turns").json() == []
    assert (
        client.get(
            "/api/v1/storage/records", params={"table": "audio_fixtures"}
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/v1/storage/records", params={"table": "sessions; DROP TABLE turns"}
        ).status_code
        == 422
    )
    assert client.get("/api/v1/redis/keys", params={"prefix": "*"}).status_code == 422
    assert client.get("/api/v1/storage/tables").json()["tables"]


def test_voice_snapshot_passes_last_draft_without_creating_task(client):
    from voice_agent.contracts import Settings
    from voice_agent.storage import uid
    from voice_agent.voice import VoiceController

    class Proposals:
        def __init__(self):
            self.calls = []

        async def understand(self, item, cfg, context, profile_override):
            self.calls.append(context)
            return {
                "proposal": {
                    "operation": "revise" if context["accepted_draft"] else "add",
                    "objective": "How does Moshi achieve full-duplex interaction?"
                    if context["accepted_draft"]
                    else "What latency did the original Moshi paper report?",
                    "acknowledgment": "I see",
                }
            }

    fake = Proposals()

    async def exercise():
        app.state.gateway = fake
        sid = app.state.store.session()["id"]
        emitted = []

        async def send(m):
            emitted.append(m)

        c = VoiceController(
            app.state.engine, fake, sid, Settings(), "vad", "turn", "model", send
        )
        c.voice_state["draft_turn_id"] = uid()
        c.revision = 1
        await c.snapshot(bytes(32000), 1)
        c.revision = 2
        await c.event("SPEECH_RESUMED")
        await c.snapshot(bytes(64000), 2)
        assert [ctx["accepted_draft"] for ctx in fake.calls] == [
            None,
            "What latency did the original Moshi paper report?",
        ]
        assert all(
            set(ctx)
            == {
                "accepted_draft",
                "previous_heard_fragment",
                "enabled_capabilities",
                "previous_handoff",
                "recent_exchange",
            }
            for ctx in fake.calls
        )
        assert fake.calls[0]["previous_handoff"] is None
        assert all(ctx["recent_exchange"] == [] for ctx in fake.calls)
        assert "preliminary_line_allowed" not in fake.calls[0]
        assert fake.calls[1]["previous_handoff"]["status"] == "ready"
        handoffs = [
            m["handoff"] for m in emitted if m["type"] == "provisional_understanding"
        ]
        assert [h["status"] for h in handoffs] == ["ready", "ready"]
        assert handoffs[0]["handoff_id"] != handoffs[1]["handoff_id"]
        drafts = [
            m["draft"] for m in emitted if m["type"] == "provisional_understanding"
        ]
        assert [d["objective"] for d in drafts] == [
            "What latency did the original Moshi paper report?",
            "How does Moshi achieve full-duplex interaction?",
        ]
        assert drafts[0]["draft_id"] == drafts[1]["draft_id"]
        events = [
            e
            for e in app.state.store.events(c.voice_state["trace_id"])
            if e["event_type"] == "VOICE_DRAFT_PROPOSAL"
        ]
        assert (
            events[-1]["state_before"]["draft"]["objective"]
            == "What latency did the original Moshi paper report?"
        )
        assert (
            events[-1]["state_after"]["draft"]["objective"]
            == "How does Moshi achieve full-duplex interaction?"
        )
        assert not app.state.agent.repository.list(session_id=sid)
        assert not app.state.agent.responses.list(session_id=sid)
        assert not app.state.store.turns(sid)
        kinds = [
            e["event_type"] for e in app.state.store.events(c.voice_state["trace_id"])
        ]
        assert kinds.count("VOICE_HANDOFF_STARTED") == 2
        assert kinds.count("VOICE_HANDOFF_READY") == 2
        assert kinds.count("VOICE_HANDOFF_SUPERSEDED") == 1
        await c.close()
        assert sid not in app.state.agent.voice_handoff.entries
        assert sid not in app.state.agent.voice_drafts

    client.portal.call(exercise)
