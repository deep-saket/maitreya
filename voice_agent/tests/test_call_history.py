import base64
import io
import time
import wave

from fastapi.testclient import TestClient
from test_voice import VoiceFixture
from voice_agent.backend.app import app

HEADERS = {"Origin": "http://127.0.0.1:8000"}


class CallGateway(VoiceFixture):
    def __init__(self):
        super().__init__()
        self.audio_inputs = []

    async def understand(self, item, settings, context):
        if item.audio:
            self.audio_inputs.append(base64.b64decode(item.audio.split(",", 1)[1]))
        return await super().understand(item, settings, context)

    async def select(self, deployment_id, modalities, capability=None):
        return {"deployment_id": deployment_id}

    async def speech(self, item, capability):
        if capability == "vad":
            return {"result": {"segments": [{"start": 0, "end": 0.5}]}}
        return await super().speech(item, capability)


def record(client, retain, turns, *, archive=False):
    sid = client.post("/api/v1/sessions").json()["id"]
    speaking = b"\x01\x00" * 640
    silence = bytes(1280)
    samples = []
    with client.websocket_connect(f"/api/v1/ws/voice/{sid}", headers=HEADERS) as ws:
        ws.send_json(
            {
                "type": "start",
                "retain_call": retain,
                "archive_call": archive,
                "vad_id": "fake-vad",
                "turn_id": "fake-turn",
                "understanding_id": "fake-gemma",
            }
        )
        assert ws.receive_json()["type"] == "ready"
        for _ in range(turns):
            for pcm in [speaking] * 13 + [silence] * 39:
                seq = len(samples)
                samples.append(pcm)
                ws.send_json(
                    {
                        "type": "frame",
                        "sequence": seq,
                        "timestamp_ms": seq * 40,
                        "data": base64.b64encode(pcm).decode(),
                    }
                )
            while (message := ws.receive_json())["type"] != "result":
                assert message["type"] != "error", message
            assert message["turn"], message
        ws.send_json({"type": "end"})
        while ws.receive()["type"] != "websocket.close":
            pass
    return sid, b"".join(samples)


def test_distinct_calls_and_input_recording_only_when_requested(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "voice.sqlite"))
    monkeypatch.setenv("STUDIO_EVENT_TRANSPORT", "inprocess")
    with TestClient(app) as client:
        app.state.gateway = CallGateway()
        app.state.engine.gateway = app.state.gateway
        first, pcm = record(client, True, 2)
        second, _ = record(client, True, 1)
        unretained, _ = record(client, False, 1)
        listed = client.get("/api/v1/calls").json()["calls"]
        assert [c["id"] for c in listed] == [second, first]
        assert all(c["status"] == "completed" and c["has_audio"] for c in listed)
        assert client.get(f"/api/v1/calls/{unretained}/audio").status_code == 404
        call = client.get(f"/api/v1/calls/{first}").json()
        assert call["duration_ms"] == len(pcm) // 32
        assert [t["number"] for t in call["turns"]] == [1, 2]
        assert all(t["status"] == "committed" for t in call["turns"])
        clips = []
        for turn in call["turns"]:
            kinds = [step["kind"] for step in turn["steps"]]
            assert kinds.index("SPEECH_STARTED") < kinds.index("PAUSE_CANDIDATE")
            assert kinds.index("INFER_COMPLETED") < kinds.index("TURN_COMMITTED")
            assert turn["final_state"]
            final = next(
                step for step in turn["steps"] if step["kind"] == "INFER_COMPLETED"
            )
            assert 0 <= final["timing_start_ms"] <= final["at_ms"]
            assert final["duration_ms"] >= 0
            acoustic = next(
                step for step in turn["steps"] if step["kind"] == "TURN_MODEL_RESULT"
            )
            assert acoustic["duration_ms"] >= 0
            clips.append(final["clip_url"])
            clip_response = client.get(clips[-1])
            assert (
                clip_response.content
                == app.state.gateway.audio_inputs[turn["number"] - 1]
            )
            with wave.open(io.BytesIO(clip_response.content)) as wav:
                clip_pcm = wav.readframes(wav.getnframes())
                assert clip_pcm and clip_pcm in pcm and len(clip_pcm) < len(pcm)
        res = client.get(f"/api/v1/calls/{first}/audio")
        assert res.headers["Cache-Control"] == "private, no-store"
        with wave.open(io.BytesIO(res.content)) as wav:
            assert wav.getframerate() == 16000
            assert wav.readframes(wav.getnframes()) == pcm
        part = client.get(
            f"/api/v1/calls/{first}/audio", headers={"Range": "bytes=0-43"}
        )
        assert part.status_code == 206 and part.content == res.content[:44]
        assert (
            client.get(
                f"/api/v1/calls/{first}/audio", headers={"Range": "bytes=999999999-"}
            ).status_code
            == 416
        )
        for _ in range(30):
            call = client.get(f"/api/v1/calls/{first}").json()
            if any(t["reply"] for t in call["turns"]):
                break
            time.sleep(0.1)
        assert any(t["reply"] for t in call["turns"])
        assert (
            client.post(
                "/api/v1/calls/delete",
                json={"from": listed[0]["started_at"], "to": "2100-01-01T00:00:00Z"},
            ).json()["deleted"]
            == 1
        )
        assert client.get(f"/api/v1/calls/{second}/audio").status_code == 404
        assert client.get(f"/api/v1/calls/{first}/audio").status_code == 200
        receipt = client.post("/api/v1/calls/delete", json={"all": True}).json()
        assert receipt["deleted"] == 1
        assert receipt["trace_ids"]
        for trace_id in receipt["trace_ids"]:
            assert client.get(f"/api/v1/traces/{trace_id}").status_code == 404
        assert all(client.get(clip).status_code == 404 for clip in clips)
        assert client.get("/api/v1/calls").json() == {"calls": []}
        assert client.get(f"/api/v1/sessions/{unretained}").status_code == 200


def test_metadata_only_call_closes_without_retaining_audio(tmp_path):
    from voice_agent.backend.call_history import (
        finish_recording,
        initialize_calls,
        start_recording,
    )
    from voice_agent.storage import Store

    store = Store(tmp_path / "metadata.sqlite")
    try:
        initialize_calls(store)
        call = store.session()["id"]
        unrelated = store.session()["id"]
        start_recording(store, call)
        finish_recording(store, call, None, "completed", duration_ms=2840)
        row = store.rows("SELECT * FROM call_records WHERE session_id=?", (call,))[0]
        assert row["pcm"] is None
        assert row["duration_ms"] == 2840
        assert row["status"] == "completed" and row["ended_at"]
        assert not store.rows("SELECT id FROM call_listener_clips")
        assert store.rows("SELECT status FROM sessions WHERE id=?", (call,)) == [
            {"status": "closed"}
        ]
        assert store.rows("SELECT status FROM sessions WHERE id=?", (unrelated,)) == [
            {"status": "idle"}
        ]
    finally:
        store.db.close()


def test_archived_call_without_recording_keeps_metadata_and_no_audio(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "metadata.sqlite"))
    monkeypatch.setenv("STUDIO_EVENT_TRANSPORT", "inprocess")
    with TestClient(app) as client:
        app.state.gateway = CallGateway()
        app.state.engine.gateway = app.state.gateway
        sid, pcm = record(client, False, 1, archive=True)
        calls = client.get("/api/v1/calls").json()["calls"]
        assert len(calls) == 1
        assert calls[0]["id"] == sid and calls[0]["status"] == "completed"
        assert calls[0]["has_audio"] is False
        assert calls[0]["duration_ms"] == len(pcm) // 32
        assert client.get(f"/api/v1/calls/{sid}/audio").status_code == 404
        assert app.state.store.rows(
            "SELECT pcm FROM call_records WHERE session_id=?", (sid,)
        ) == [{"pcm": None}]
        assert not app.state.store.rows(
            "SELECT 1 FROM call_listener_clips WHERE session_id=?", (sid,)
        )
        detail = client.get(f"/api/v1/calls/{sid}").json()
        assert detail["turns"] and detail["turns"][0]["status"] == "committed"
        assert all(
            not step.get("clip_url")
            for turn in detail["turns"]
            for step in turn["steps"]
        )
