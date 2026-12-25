"""Regression tests for correctness/privacy defects found in the completion review."""

import asyncio
import json

import pytest
from test_core import SEMANTIC, FixtureGateway
from voice_agent.contracts import Input, Settings
from voice_agent.core import Engine
from voice_agent.foundation import FoundationGateway, GatewayError
from voice_agent.storage import Store, redact
from voice_agent.voice import VoiceController


@pytest.fixture
def store(tmp_path):
    value = Store(str(tmp_path / "review.sqlite"))
    yield value
    value.db.close()


def metadata(capability="chat", inputs=None, outputs=None):
    return {
        "deployment_id": "selected",
        "registry_ready": True,
        "name": "fixture",
        "capabilities": [capability],
        "modalities": {"inputs": inputs or [["text"]], "outputs": outputs or ["text"]},
    }


@pytest.mark.asyncio
async def test_gateway_checks_modalities_for_acoustic_models():
    gateway = FoundationGateway()

    async def discover():
        return [metadata("turn_completion", [["text"]], ["turn_signal"])]

    gateway.discover = discover
    with pytest.raises(GatewayError):
        await gateway.select("selected", ["audio"], "turn_completion")


@pytest.mark.asyncio
async def test_gateway_rejects_wrong_console_deployment():
    gateway = FoundationGateway()

    async def select(*args):
        return metadata()

    async def request(*args):
        return {
            "attempts": [
                {
                    "deployment_id": "unexpected",
                    "message": {"content": json.dumps(SEMANTIC)},
                }
            ]
        }

    gateway.select, gateway.request = select, request
    with pytest.raises(GatewayError, match="unexpected understanding deployment"):
        await gateway.understand(
            Input(text="test"), Settings(), {"version": "empty-v1"}
        )


@pytest.mark.asyncio
async def test_invalid_model_json_never_exposes_rejected_content():
    gateway = FoundationGateway()

    async def select(*args):
        return metadata()

    async def request(*args):
        return {
            "attempts": [
                {
                    "deployment_id": "selected",
                    "message": {"content": "<think>private reasoning</think>"},
                }
            ]
        }

    gateway.select, gateway.request = select, request
    with pytest.raises(GatewayError) as failure:
        await gateway.understand(
            Input(text="test"), Settings(), {"version": "empty-v1"}
        )
    assert "private reasoning" not in str(failure.value)
    assert "<think>" not in str(failure.value)
    assert "schema validation" in str(failure.value)


@pytest.mark.asyncio
async def test_graph_checks_model_credentials_before_checkpointing(store, tmp_path):
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    secret = "gw_" + "x" * 30

    class Sensitive(FixtureGateway):
        async def understand(self, *args):
            return {
                "semantic": {**SEMANTIC, "parameters": {"apiKey": secret}},
                "model": {"name": "fixture"},
                "raw_output": secret,
                "latency_ms": 1,
            }

    async with AsyncSqliteSaver.from_conn_string(
        str(tmp_path / "checkpoints")
    ) as saver:
        await saver.setup()
        engine = Engine(store, Sensitive(), saver)
        result = await engine.execute(
            store.session()["id"], Input(text="test"), Settings(), revision=4
        )
        state = await engine.graph.aget_state(
            {"configurable": {"thread_id": result["turn"]["turn_id"]}}
        )
        assert secret not in json.dumps(state.values)
        assert secret not in json.dumps(result)
        assert store.rows("SELECT revision FROM turns")[0]["revision"] == 4


def test_redaction_keeps_generation_metadata_and_omits_audio():
    result = redact(
        {
            "max_tokens": 1500,
            "token_usage": {"input_tokens": 5},
            "apiKey": "secret-value",
            "nested": {"Raw_Audio": "bytes"},
            "text": "data:audio/wav;base64,AAA=",
        }
    )
    assert result["max_tokens"] == 1500
    assert result["token_usage"]["input_tokens"] == 5
    assert result["apiKey"] == "[REDACTED]"
    assert not result["nested"]
    assert result["text"] == "[AUDIO OMITTED]"


@pytest.mark.asyncio
async def test_empty_input_rejected_without_creating_trace(store):
    with pytest.raises(ValueError, match="Nonempty"):
        await Engine(store, FixtureGateway()).execute(
            store.session()["id"], Input(text="  "), Settings()
        )
    assert not store.rows("SELECT * FROM traces")


async def push_window(controller):
    for _ in range(12):
        controller.enqueue(b"\x01\x00" * (1280 // 2))
    controller.enqueue(b"\x01\x00" * (640 // 2))
    await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_failed_semantic_voice_attempt_does_not_automatically_retry(store):
    class Invalid(FixtureGateway):
        calls = 0
        vad_calls = 0

        async def understand(self, *args):
            self.calls += 1
            return {"semantic": {"intent": "invalid"}}

        async def speech(self, item, capability):
            if capability == "vad":
                self.vad_calls += 1
                return {
                    "result": {
                        "segments": [{"start": 0, "end": 0.5}]
                        if self.vad_calls == 1
                        else []
                    }
                }
            return {
                "events": [{"type": "turn", "state": "complete", "confidence": 0.9}]
            }

    gateway = Invalid()
    engine = Engine(store, gateway)

    async def send(message):
        pass

    controller = VoiceController(
        engine, gateway, store.session()["id"], Settings(), "vad", "turn", "chat", send
    )
    task = asyncio.create_task(controller.run())
    try:
        for _ in range(8):
            await push_window(controller)
        assert gateway.calls == 1
        assert not store.turns()
        assert not controller.active
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_unclassified_speech_cannot_pass_commit_barrier(store):
    inference_started = asyncio.Event()
    release_inference = asyncio.Event()
    vad_started = asyncio.Event()
    release_vad = asyncio.Event()

    class Slow(FixtureGateway):
        vad_calls = 0

        async def understand(self, *args):
            inference_started.set()
            await release_inference.wait()
            return await super().understand(*args)

        async def speech(self, item, capability):
            if capability == "vad":
                self.vad_calls += 1
                if self.vad_calls == 4:
                    vad_started.set()
                    await release_vad.wait()
                return {
                    "result": {
                        "segments": [{"start": 0, "end": 0.5}]
                        if self.vad_calls in (1, 4)
                        else []
                    }
                }
            return {
                "events": [{"type": "turn", "state": "complete", "confidence": 0.9}]
            }

    gateway = Slow()
    engine = Engine(store, gateway)

    async def send(message):
        pass

    controller = VoiceController(
        engine, gateway, store.session()["id"], Settings(), "vad", "turn", "chat", send
    )
    task = asyncio.create_task(controller.run())
    try:
        for _ in range(3):
            await push_window(controller)
        await asyncio.wait_for(inference_started.wait(), 1)
        await push_window(controller)
        await asyncio.wait_for(vad_started.wait(), 1)
        release_inference.set()
        await asyncio.sleep(0.05)
        assert not store.turns(), "Unclassified received audio must block commitment."
        release_vad.set()
        for _ in range(20):
            await asyncio.sleep(0.005)
        assert not store.turns(), "Detected resumption invalidates the candidate."
        assert controller.revision == 2
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_voice_failure_trace_is_aborted_and_raw_error_is_redacted(store):
    class Failure(FixtureGateway):
        async def speech(self, *args):
            raise GatewayError("worker unavailable")

    async def send(message):
        pass

    controller = VoiceController(
        Engine(store, Failure()),
        Failure(),
        store.session()["id"],
        Settings(),
        "vad",
        "turn",
        "chat",
        send,
    )
    task = asyncio.create_task(controller.run())
    await push_window(controller)
    with pytest.raises(GatewayError):
        await task
    assert store.rows("SELECT status FROM traces")[0]["status"] == "aborted"


@pytest.mark.asyncio
async def test_voice_proposal_uses_one_bounded_audio_request():
    from test_core import audio_url

    gateway = FoundationGateway()
    calls = []

    async def discover():
        return [metadata("chat", [["text", "audio"]])]

    async def request(method, path, payload, timeout):
        calls.append((method, path, payload))
        return {
            "attempts": [
                {
                    "deployment_id": "selected",
                    "message": {
                        "content": '{"operation":"revise","objective":"What is Mimi?","acknowledgment":null}'
                    },
                }
            ]
        }

    gateway.discover, gateway.request = discover, request
    previous = {
        "accepted_draft": "What is Moshi?",
        "enabled_capabilities": ["research.qa.retrieve"],
    }
    result = await gateway.understand(
        Input(audio=audio_url(), deployment_id="selected"),
        Settings(),
        previous,
        profile_override="module1_voice_proposal",
    )
    assert result["proposal"]["objective"] == "What is Mimi?"
    assert "semantic" not in result
    assert len(calls) == 1
    _, path, payload = calls[0]
    assert path == "/v1/console/runs" and payload["primary_id"] == "selected"
    assert payload["request"]["max_tokens"] == 256
    assert "What is Moshi?" in payload["request"]["messages"][0]["content"]
    assert [part["type"] for part in payload["request"]["messages"][1]["content"]] == [
        "audio_url"
    ]


@pytest.mark.asyncio
async def test_exact_vad_caches_discovery_but_checks_real_route_on_every_frame(
    monkeypatch,
):
    from voice_agent.contracts import Input
    from voice_agent.voice import pcm_wav

    gateway = FoundationGateway()
    selected = []
    posted = []
    clock = 0.0
    wrong_route = False

    async def select(model_id, inputs, capability):
        selected.append((model_id, inputs, capability))
        return {"deployment_id": model_id}

    async def request(method, path, payload):
        posted.append(payload["deployment_id"])
        return {
            "route": {"deployment_id": "wrong" if wrong_route else posted[-1]},
            "result": {"segments": []},
        }

    monkeypatch.setattr("voice_agent.foundation.monotonic", lambda: clock)
    monkeypatch.setattr(gateway, "select", select)
    monkeypatch.setattr(gateway, "request", request)
    item = Input(audio=pcm_wav(bytes(16000)), deployment_id="vad-one")
    await gateway.speech(item, "vad")
    await gateway.speech(item, "vad")
    assert selected == [("vad-one", ["audio"], "voice_activity_detection")]
    assert posted == ["vad-one", "vad-one"]

    wrong_route = True
    with pytest.raises(GatewayError, match="unexpected VAD deployment"):
        await gateway.speech(item, "vad")
    wrong_route = False
    await gateway.speech(item, "vad")
    assert len(selected) == 2

    clock = 11.0
    await gateway.speech(item, "vad")
    await gateway.speech(item.model_copy(update={"deployment_id": "vad-two"}), "vad")
    assert [row[0] for row in selected] == ["vad-one", "vad-one", "vad-one", "vad-two"]
