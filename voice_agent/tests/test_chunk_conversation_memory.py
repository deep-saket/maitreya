"""Deterministic wiring checks; no claim about model reference accuracy."""

import asyncio
import json

from fastapi.testclient import TestClient
from voice_agent.backend.app import app
from voice_agent.contracts import Input, Settings
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.storage import Store
from voice_agent.voice import VoiceController


def test_chunks_receive_bounded_published_dialogue_from_only_their_session(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "chunk-memory.sqlite"))
    monkeypatch.setenv("STUDIO_EVENT_TRANSPORT", "inprocess")
    captured = []
    replies = {}

    class Gateway:
        async def understand(self, item, cfg, context, profile_override=None):
            if profile_override == "module1_voice_proposal":
                captured.append(context)
                return {
                    "proposal": {
                        "operation": "add",
                        "objective": "What is low-rank adaptation's memory usage?",
                        "heard_fragment": "What about its memory usage?",
                    }
                }
            return {
                "semantic": {
                    "speech_act": "question",
                    "intent": "ask",
                    "objectives": [item.text],
                    "entities": {},
                    "parameters": {},
                    "constraints": [],
                    "dependencies": [],
                    "corrections": [],
                    "ambiguities": [],
                },
                "model": {"name": "deterministic fixture"},
                "latency_ms": 0,
            }

        async def text(self, messages, deployment_id=None, settings=None):
            if '"eligible_kinds"' in messages[0]["content"]:
                return {
                    "content": json.dumps(
                        {"kind": "none", "text": None, "basis": "none"}
                    )
                }
            return {"content": replies[messages[-1]["content"]]}

    async def send(message):
        pass

    with TestClient(app) as client:

        async def exercise():
            gateway = Gateway()
            app.state.gateway = gateway
            app.state.engine.gateway = gateway
            app.state.agent.responses.gateway = gateway
            cfg = Settings(event_transport="inprocess")
            sid = app.state.store.session()["id"]
            unrelated = app.state.store.session()["id"]

            async def publish(session_id, question, answer):
                replies[question] = answer
                out = await app.state.engine.execute(
                    session_id, Input(text=question), cfg
                )
                assert out.get("turn"), out
                result = await app.state.agent.consume(out["turn"], input_text=question)
                (response,) = result["responses"]
                assert response["delivery_status"] == "PUBLISHED_UI"

            for number in range(3):
                await publish(
                    sid,
                    f"Explain low-rank adaptation example {number}.",
                    f"LoRA example {number}. " + "A bounded explanation. " * 30,
                )
            await publish(
                unrelated,
                "Explain a different topic.",
                "UNRELATED_SESSION_CONTENT must stay in its own session.",
            )
            before_turns = len(app.state.store.turns())
            before_outbox = len(app.state.store.rows("SELECT * FROM outbox"))
            for session_id in (sid, app.state.store.session()["id"]):
                controller = VoiceController(
                    app.state.engine,
                    gateway,
                    session_id,
                    cfg,
                    "vad",
                    "turn",
                    "understanding",
                    send,
                )
                app.state.voice_controllers[session_id] = controller
                try:
                    await controller.apply_vad_window(
                        b"\x01\x00" * 8000,
                        [{"start": 0, "end": 0.5}],
                        "fixture",
                        1,
                    )
                    await controller.snapshot(
                        bytes(controller.active), controller.revision
                    )
                    await asyncio.wait_for(controller.early_task, 1)
                    recent = captured[-1]["recent_exchange"]
                    if session_id == sid:
                        assert len(recent) == 4
                        assert recent[0]["content"].endswith("example 1.")
                        assert recent[2]["content"].endswith("example 2.")
                        assert all(len(item["content"]) <= 320 for item in recent)
                    else:
                        assert recent == []
                    assert "UNRELATED_SESSION_CONTENT" not in json.dumps(recent)
                    events = app.state.store.events(controller.voice_state["trace_id"])
                    hearing = next(
                        e for e in events if e["event_type"] == "VOICE_DRAFT_PROPOSAL"
                    )
                    assert (
                        hearing["state_after"]["context_snapshot"]["recent_exchange"]
                        == recent
                    )
                    response = next(
                        e for e in events if e["event_type"] == "VOICE_RESPONSE_CONTEXT"
                    )
                    response_memory = response["state_after"]["context_snapshot"][
                        "conversation_context"
                    ]["messages"]
                    assert len(response_memory) == len(recent)
                    assert all(len(item["content"]) <= 480 for item in response_memory)
                    assert "UNRELATED_SESSION_CONTENT" not in json.dumps(
                        response_memory
                    )
                    assert not app.state.agent.repository.list(session_id=session_id)
                finally:
                    await controller.close()
                    app.state.voice_controllers.pop(session_id, None)
            assert len(app.state.store.turns()) == before_turns
            assert len(app.state.store.rows("SELECT * FROM outbox")) == before_outbox
            assert not app.state.store.rows("SELECT * FROM call_listener_clips")

        client.portal.call(exercise)


def test_chunk_reference_guidance_preserves_custom_prompt_and_active_version():
    store = Store(":memory:")
    try:
        prompts = PromptRegistry(store)
        profile = "module1_voice_proposal"
        original = prompts.snapshot(profile)
        template = "Custom extraction only. Context data: {{context}}"
        custom = prompts.draft(profile, template, "fixture custom prompt")
        prompts.activate(profile, custom["version"])
        context = {
            "recent_exchange": [
                {"role": "user", "content": "Explain LoRA."},
                {"role": "assistant", "content": "LoRA adapts a model."},
            ]
        }
        composed = prompts.compose(profile, context=context)
        assert composed["rendered"].startswith("Custom extraction only.")
        assert "resolve a uniquely clear reference" in composed["rendered"]
        assert "Do not include past requests" in composed["rendered"]
        assert prompts.snapshot(profile)["template"] == template
        assert prompts.snapshot(profile)["version"] == custom["version"]
        assert (
            "resolve a uniquely clear reference"
            not in prompts.compose(profile, context={"recent_exchange": []})["rendered"]
        )
        prompts.activate(profile, original["version"])
        assert prompts.snapshot(profile)["template"] == original["template"]
    finally:
        store.db.close()
