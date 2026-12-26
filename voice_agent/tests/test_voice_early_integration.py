import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_voice_speaker import STATE, TURN, Harness
from voice_agent.backend.app import app
from voice_agent.contracts import Settings
from voice_agent.core import Engine
from voice_agent.response.schemas import EarlyResponseContext, EarlySpeechCandidate
from voice_agent.storage import Store
from voice_agent.voice import VoiceController

from voice_agent import voice_speaker


@pytest.mark.asyncio
async def test_controller_style_empty_progress_does_not_suppress_ack(monkeypatch):
    h = Harness(monkeypatch)
    try:
        h.speaker.offer(TURN, STATE, lambda: True, progress=lambda allowed: None)
        await h.wait_for(lambda: "VOICE_ACK_AUDIO_STARTED" in h.events)
        h.publish()
        await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
        assert h.calls == ["Sure.", "Two plus two equals four."]
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("receipt", ["complete", "partial", "scheduled_only"])
async def test_spoken_continuation_requires_complete_rendered_prefix(
    monkeypatch, receipt
):
    h = Harness(monkeypatch)
    prefix = "LoRA means Low-Rank Adaptation."

    async def render(gateway, deployment_id, text):
        h.calls.append(text)
        yield 16000, b"\x01\x00" * 8000
        yield 16000, b"\x02\x00" * 8000

    monkeypatch.setattr(voice_speaker, "stream_tts", render)
    full = prefix + " It trains small update matrices."
    state = {**STATE, "session_id": "session", "turn_revision": 1, "chunk_id": "chunk"}
    turn = {**TURN, "call_draft_id": "draft", "turn_revision": 1}
    try:
        h.speaker.offer(
            {},
            state,
            lambda: True,
            text=prefix,
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(
            lambda: any(x["type"] == "assistant_audio_done" for x in h.frames)
        )
        playback_id = next(
            x["playback_id"] for x in h.frames if x["type"] == "assistant_audio"
        )
        sent = h.speaker.browser_deliveries[playback_id]["sent_ms"]
        if receipt != "scheduled_only":
            played = sent if receipt == "complete" else sent / 2
            h.speaker.browser_progress(
                playback_id,
                played,
                sent - played,
                "completed" if receipt == "complete" else "interrupted",
            )
        h.publish(full)
        h.speaker.offer(turn, state, lambda: True)
        await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
        assert h.calls[-1] == (
            "It trains small update matrices." if receipt == "complete" else full
        )
        assert h.payload["text_content"] == full
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
async def test_replaced_chunk_stops_only_its_own_audio(monkeypatch):
    h = Harness(monkeypatch)
    h.hold = True
    try:
        h.speaker.offer(
            {},
            {**STATE, "chunk_id": "old"},
            lambda: True,
            text="An old explanation.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(lambda: "VOICE_PROGRESS_AUDIO_STARTED" in h.events)
        old_id = h.speaker.playback_id
        h.speaker.supersede_chunk("unrelated")
        assert h.speaker.playback_id == old_id
        h.speaker.supersede_chunk("old")
        await h.wait_for(
            lambda: any(row.get("type") == "assistant_audio_stop" for row in h.frames)
        )
        assert h.frames[-1] == {"type": "assistant_audio_stop", "playback_id": old_id}
        assert h.speaker.playback_id is None
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pause_confirmation", [False, True])
async def test_invalid_final_schema_asks_once_and_rearms_without_retry(
    tmp_path, pause_confirmation
):
    class BrokenGateway:
        calls = 0

        async def understand(self, *args, **kwargs):
            self.calls += 1
            raise ValueError("Model output failed semantic schema validation: entities")

        async def speech(self, *args, **kwargs):
            return {
                "events": [{"type": "turn", "state": "complete", "confidence": 1.0}]
            }

    class Speaker:
        def __init__(self):
            self.lines = []

        async def interrupt(self):
            pass

        def offer(self, turn, state, valid, **kwargs):
            assert valid()
            self.lines.append(kwargs["text"])

    store = Store(str(tmp_path / "invalid-final.sqlite"))
    sid = store.session()["id"]
    gateway = BrokenGateway()
    speaker = Speaker()
    speaker.lines = []

    async def send(message):
        pass

    controller = VoiceController(
        Engine(store, gateway),
        gateway,
        sid,
        Settings(),
        "vad",
        "turn",
        "model",
        send,
        speaker=speaker,
    )
    controller.revision = 1
    controller.active = bytearray(b"\x01\x00" * 8000)
    try:
        await controller.finalize(
            bytes(controller.active), 1, pause_confirmation=pause_confirmation
        )
        for _ in range(4):
            await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        assert gateway.calls == 1
        assert len(speaker.lines) == 1 and "repeat" in speaker.lines[0]
        assert not controller.active and not store.turns(sid)
        assert not store.rows("SELECT * FROM outbox")
    finally:
        await controller.close()
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("same_meaning", [False, True])
async def test_newer_chunk_with_no_candidate_cannot_leave_an_old_prefix_queued(
    tmp_path,
    same_meaning,
):
    store = Store(str(tmp_path / "superseded.sqlite"))
    sid = store.session()["id"]
    stopped = []
    speaker = SimpleNamespace(supersede_chunk=stopped.append)

    async def send(message):
        pass

    controller = VoiceController(
        Engine(store, None),
        None,
        sid,
        Settings(),
        "vad",
        "turn",
        "model",
        send,
        speaker=speaker,
    )
    controller.revision = 1
    controller.voice_state["draft_turn_id"] = "draft"

    class Planner:
        async def propose(self, context, **kwargs):
            if context.chunk_id == "old":
                return EarlySpeechCandidate(
                    kind="answer_prefix",
                    text="LoRA means Low-Rank Adaptation.",
                    basis="model_knowledge",
                )
            return None

    try:
        for chunk in ["old", "new"]:
            context = EarlyResponseContext(
                session_id=sid,
                draft_id="draft",
                chunk_id=chunk,
                turn_revision=1,
                audio_boundary_ms=1000 if chunk == "old" else 2000,
                objective="What is LoRA?" if chunk == "old" or same_meaning else None,
            )
            controller.prepare_early_response(
                Planner(), context, dict(controller.voice_state)
            )
            await controller.early_task
        assert controller.early_chunk_id == "new"
        candidate = controller.progress.take(1, 0, 0)
        assert (candidate.context["chunk_id"] if candidate else None) == (
            "old" if same_meaning else None
        )
        assert stopped == ([] if same_meaning else ["old"])
        events = store.events(controller.voice_state["trace_id"])
        queued = next(
            event for event in events if event["event_type"] == "VOICE_PROGRESS_QUEUED"
        )
        assert queued["state_after"]["chunk_id"] == "old"
        assert same_meaning or any(
            event["event_type"] == "VOICE_EARLY_SPEECH_DISCARDED" for event in events
        )
    finally:
        await controller.close()
        store.db.close()


@pytest.mark.parametrize("resume", [False, True])
def test_metadata_chunk_flows_from_hearing_to_response_and_quiet_playback(
    tmp_path, monkeypatch, resume
):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "early.sqlite"))
    monkeypatch.setenv("STUDIO_EVENT_TRANSPORT", "inprocess")

    class Gateway:
        async def understand(self, item, cfg, context, profile_override):
            assert profile_override == "module1_voice_proposal"
            assert "preliminary_line_allowed" not in context
            return {
                "proposal": {
                    "operation": "add",
                    "objective": "What is LoRA?",
                    "heard_fragment": "What is LoRA?",
                }
            }

        async def text(self, messages, deployment_id, settings):
            assert deployment_id == "fixture-text"
            assert all(isinstance(message["content"], str) for message in messages)
            assert '"current_tasks": []' in messages[0]["content"]
            return {
                "content": json.dumps(
                    {
                        "kind": "answer_prefix",
                        "text": "LoRA means Low-Rank Adaptation.",
                        "basis": "model_knowledge",
                    }
                )
            }

    class Speaker:
        last_ack = -7.0

        def __init__(self):
            self.lines = []

        async def interrupt(self):
            pass

        def offer(self, turn, state, valid, **kwargs):
            assert valid()
            self.lines.append((state, kwargs))

    with TestClient(app) as client:

        async def exercise():
            fake = Gateway()
            app.state.gateway = fake
            app.state.agent.responses.gateway = fake
            sid = app.state.store.session()["id"]
            messages = []

            async def send(message):
                messages.append(message)

            speaker = Speaker()
            speaker.lines = []
            controller = VoiceController(
                app.state.engine,
                fake,
                sid,
                Settings(minimum_pause_seconds=5, text_deployment_id="fixture-text"),
                "vad",
                "turn",
                "model",
                send,
                speaker=speaker,
            )
            app.state.voice_controllers[sid] = controller
            try:
                await controller.apply_vad_window(
                    b"\x01\x00" * 8000, [{"start": 0, "end": 0.5}], "fixture", 1
                )
                await controller.snapshot(bytes(controller.active), controller.revision)
                await asyncio.wait_for(controller.early_task, 1)
                assert not speaker.lines
                if resume:
                    await controller.invalidate()
                await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
                await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
                assert len(speaker.lines) == (0 if resume else 1)
                if not resume:
                    state, speech = speaker.lines[0]
                    assert speech["text"] == "LoRA means Low-Rank Adaptation."
                    assert state["chunk_id"] and state["basis"] == "model_knowledge"
                    assert speech["progress_kind"] == "answer_prefix"
                events = app.state.store.events(controller.voice_state["trace_id"])
                kinds = [event["event_type"] for event in events]
                assert "VOICE_RESPONSE_CONTEXT" in kinds
                assert "VOICE_EARLY_SPEECH_PROPOSED" in kinds
                assert (
                    "VOICE_EARLY_SPEECH_DISCARDED"
                    if resume
                    else "VOICE_EARLY_SPEECH_SELECTED"
                ) in kinds
                assert not app.state.agent.repository.list(session_id=sid)
                assert not app.state.store.turns(sid)
                assert not app.state.store.rows("SELECT * FROM call_listener_clips")
                assert all(
                    event["module_id"] == "module-3"
                    for event in events
                    if event["event_type"].startswith("VOICE_EARLY_SPEECH")
                )
            finally:
                await controller.close()
                app.state.voice_controllers.pop(sid, None)

        client.portal.call(exercise)
