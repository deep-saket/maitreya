import asyncio
import base64
import io
import json
import sqlite3
import wave

import pytest
from voice_agent.architecture import registry
from voice_agent.contracts import Input, Settings
from voice_agent.core import Engine
from voice_agent.foundation import FoundationGateway, GatewayError, validate_audio
from voice_agent.storage import Store, redact

SEMANTIC = {
    "speech_act": "request",
    "intent": "travel",
    "objectives": ["travel"],
    "entities": {},
    "parameters": {},
    "constraints": [],
    "dependencies": [],
    "corrections": [],
    "ambiguities": [],
}


class FixtureGateway:
    async def understand(self, item, settings, context):
        return {
            "semantic": json.loads(json.dumps(SEMANTIC)),
            "model": {"name": "deterministic fixture; not a real model"},
            "latency_ms": 0,
        }


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "test.db"))
    yield s
    s.db.close()


@pytest.mark.asyncio
async def test_commit_and_atomic_outbox(store):
    engine = Engine(store, FixtureGateway())
    sid = store.session()["id"]
    result = await engine.execute(sid, Input(text="travel"), Settings())
    assert {key: result["turn"]["semantic"][key] for key in SEMANTIC} == SEMANTIC
    assert result["turn"]["semantic"]["domain_relevance"] == "UNKNOWN"
    assert len(store.turns()) == len(store.rows("SELECT * FROM outbox")) == 1
    events = store.events(result["trace_id"])
    assert events[0]["output"]["bypassed"] == ["VAD", "acoustic turn detection"]
    assert events[-1]["event_type"] == "TURN_COMMITTED"
    assert any(e["state_diff"] for e in events)
    with pytest.raises(sqlite3.IntegrityError):
        store.write("INSERT INTO turns SELECT * FROM turns")


@pytest.mark.asyncio
async def test_invalid_model_output_never_commits(store):
    class Bad(FixtureGateway):
        async def understand(self, *args):
            return {"semantic": {"intent": "broken"}}

    result = await Engine(store, Bad()).execute(
        store.session()["id"], Input(text="test"), Settings()
    )
    assert result["error"] and result["turn"] is None
    assert not store.turns() and not store.rows("SELECT * FROM outbox")
    assert any(e["execution_status"] == "failed" for e in store.events())


@pytest.mark.asyncio
async def test_stop_rejects_inflight_commit(store):
    entered = asyncio.Event()
    resume = asyncio.Event()

    class Slow(FixtureGateway):
        async def understand(self, *args):
            entered.set()
            await resume.wait()
            return await super().understand(*args)

    engine = Engine(store, Slow())
    sid = store.session()["id"]
    task = asyncio.create_task(engine.execute(sid, Input(text="test"), Settings()))
    await entered.wait()
    store.write("UPDATE sessions SET status='closed' WHERE id=?", (sid,))
    resume.set()
    result = await task
    assert result["error"] and not store.turns()


@pytest.mark.asyncio
async def test_session_isolation_and_busy_guard(store):
    entered = asyncio.Event()
    resume = asyncio.Event()

    class Slow(FixtureGateway):
        async def understand(self, *args):
            entered.set()
            await resume.wait()
            return await super().understand(*args)

    engine = Engine(store, Slow())
    sid = store.session()["id"]
    task = asyncio.create_task(engine.execute(sid, Input(text="one"), Settings()))
    await entered.wait()
    with pytest.raises(ValueError, match="active turn"):
        await engine.execute(sid, Input(text="two"), Settings())
    resume.set()
    await task
    other = await engine.execute(
        store.session()["id"], Input(text="three"), Settings(context_provider="fixture")
    )
    assert other["turn"]["context_version"] == "travel-v1"
    assert len(store.turns()) == 2


def audio_url():
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(32000))
    return "data:audio/wav;base64," + base64.b64encode(b.getvalue()).decode()


@pytest.mark.asyncio
async def test_audio_never_persists_even_in_checkpoint(store, tmp_path):
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    class Audio(FixtureGateway):
        async def understand(self, item, *args):
            assert item.audio
            return await super().understand(item, *args)

    checkpoint = str(tmp_path / "checkpoint.db")
    async with AsyncSqliteSaver.from_conn_string(checkpoint) as saver:
        await saver.setup()
        engine = Engine(store, Audio(), saver)
        result = await engine.execute(
            store.session()["id"],
            Input(audio=audio_url(), boundary="manual_stop"),
            Settings(),
        )
        assert result["turn"] and not result["turn"]["audio_retained"]
        config = {"configurable": {"thread_id": result["turn"]["turn_id"]}}
        state = await engine.graph.aget_state(config)
        assert "audio" not in state.values["input"]
    persisted = json.dumps(store.events()) + json.dumps(
        store.rows("SELECT input_json FROM traces")
    )
    assert "data:audio" not in persisted


def test_audio_validation():
    assert validate_audio(audio_url())[1] == 1
    for value in (
        "data:audio/webm;base64,AAAA",
        "data:audio/wav;base64,AAAA",
        "https://example.com/a.wav",
    ):
        with pytest.raises(ValueError):
            validate_audio(value)


def test_redaction():
    secret = "gw_" + "a" * 40
    assert secret not in json.dumps(
        redact(
            {
                "text": secret,
                "authorization": "Bearer hi",
                "audio": "hidden",
                "nested": {"password": "x"},
            }
        )
    )
    assert redact({"api_key": "x"})["api_key"] == "[REDACTED]"


def test_registry_references_and_graph(store):
    graph = Engine(store, FixtureGateway()).export_graph()
    ids = {n["id"] for n in graph["nodes"]}
    for level in ("system", "module-1"):
        r = registry(level)
        components = {n["id"] for n in r["nodes"]}
        assert len(components) == len(r["nodes"])
        for e in r["edges"]:
            assert e["source"] in components and e["target"] in components
        for n in r["nodes"]:
            assert set(n["graph_node_ids"]) <= ids
    assert any(e["conditional"] for e in graph["edges"])


@pytest.mark.asyncio
async def test_exact_deployment_no_fallback():
    gateway = FoundationGateway()

    async def discover():
        return [
            {
                "deployment_id": "one",
                "registry_ready": True,
                "capabilities": ["chat"],
                "modalities": {"inputs": [["text"]], "outputs": ["text"]},
            }
        ]

    gateway.discover = discover
    assert (await gateway.select("one", ["text"]))["deployment_id"] == "one"
    with pytest.raises(GatewayError):
        await gateway.select("other", ["text"])
    with pytest.raises(GatewayError):
        await gateway.select("one", ["text", "audio"])


def test_settings_reject_unsupported_retention():
    with pytest.raises(ValueError):
        Settings(raw_audio_retention=True)
    with pytest.raises(ValueError):
        Settings(timeout_seconds=999)


@pytest.mark.asyncio
async def test_normal_finalization_cannot_commit_a_provisional_model_response(tmp_path):
    class Provisional(FixtureGateway):
        async def understand(self, *args, **kwargs):
            out = await super().understand(*args, **kwargs)
            out["semantic"]["understanding_status"] = "PROVISIONAL"
            return out

    store = Store(str(tmp_path / "provisional-commit.sqlite"))
    try:
        eng = Engine(store, Provisional())
        sid = store.session()["id"]
        result = await eng.execute(sid, Input(text="Not finished"), Settings())
        assert result["turn"] is None
        assert "Provisional understanding cannot commit" in result["error"]
        assert not store.turns(sid)
    finally:
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result",
    [
        None,
        {},
        {"segments": None},
        {"segments": "speech"},
        {"segments": [None]},
        {"segments": [{"start": 0}]},
        {"segments": [{"start": True, "end": 0.5}]},
        {"segments": [{"start": "0", "end": 0.5}]},
        {"segments": [{"start": float("nan"), "end": 0.5}]},
        {"segments": [{"start": 0, "end": float("inf")}]},
        {"segments": [{"start": -0.1, "end": 0.5}]},
        {"segments": [{"start": 0.5, "end": 0.5}]},
        {"segments": [{"start": 0.6, "end": 0.5}]},
        {"segments": [{"start": 0, "end": 1.0001}]},
    ],
)
async def test_invalid_vad_intervals_never_establish_verified_speech(result):
    gateway = FoundationGateway()
    selected = []

    async def select(deployment_id, inputs, capability):
        selected.append(deployment_id)
        return {"deployment_id": deployment_id}

    async def request(*args):
        return {"route": {"deployment_id": "vad"}, "result": result}

    gateway.select, gateway.request = select, request
    item = Input(audio=audio_url(), deployment_id="vad")
    with pytest.raises(GatewayError, match="invalid VAD speech intervals"):
        await gateway.speech(item, "vad")
    assert "vad" not in gateway.verified
    assert gateway._vad_selection is None
    # Malformed inference cannot keep a cached compatibility selection alive.
    with pytest.raises(GatewayError):
        await gateway.speech(item, "vad")
    assert selected == ["vad", "vad"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "segments", [[], [{"start": 0, "end": 1}], [{"start": 0.2, "end": 0.7}]]
)
async def test_vad_accepts_valid_silence_and_clip_bounded_intervals(segments):
    gateway = FoundationGateway()

    async def select(*args):
        return {"deployment_id": "vad"}

    async def request(*args):
        return {"route": {"deployment_id": "vad"}, "result": {"segments": segments}}

    gateway.select, gateway.request = select, request
    out = await gateway.speech(Input(audio=audio_url(), deployment_id="vad"), "vad")
    assert out["result"]["segments"] == segments
    assert gateway.verified["vad"]["kind"] == "clip VAD"


def test_audio_validation_rejects_zero_sample_rate_without_server_error():
    raw = bytearray(base64.b64decode(audio_url().split(",", 1)[1]))
    raw[24:28] = bytes(4)
    invalid = "data:audio/wav;base64," + base64.b64encode(raw).decode()
    with pytest.raises(ValueError, match="16 kHz"):
        validate_audio(invalid)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "shape, expected",
    [
        ("correction", ["How does Moshi work?"]),
        ("addition", ["What latency was reported?", "How does Moshi work?"]),
    ],
)
async def test_live_final_routes_only_current_objectives(
    store, monkeypatch, shape, expected
):
    from voice_agent.prompts.registry import PromptRegistry
    from voice_agent.voice import pcm_wav

    gateway = FoundationGateway(PromptRegistry(store))

    async def choose(*args):
        return {"deployment_id": "pinned"}

    async def respond(method, path, payload, timeout):
        assert payload["primary_id"] == "pinned"
        prompt = payload["request"]["messages"][0]["content"]
        assert "turn_shape" in prompt and "private operational data" not in prompt
        return {
            "attempts": [
                {
                    "deployment_id": "pinned",
                    "message": json.dumps(
                        {
                            "turn_shape": shape,
                            "speech_act": "question",
                            "objectives": [
                                "What latency was reported?",
                                "How does Moshi work?",
                            ],
                        }
                    ),
                }
            ]
        }

    monkeypatch.setattr(gateway, "select", choose)
    monkeypatch.setattr(gateway, "request", respond)
    result = await gateway.understand(
        Input(
            audio=pcm_wav(bytes(32000)),
            deployment_id="pinned",
            boundary="automatic_turn",
        ),
        Settings(),
        {"operational_context": "private operational data"},
    )
    assert result["semantic"]["objectives"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("utterance", ["Understand the spoken user input.", "as well"])
async def test_listener_instruction_or_fragment_is_never_committed(store, utterance):
    class Echo(FixtureGateway):
        async def understand(self, *args, **kwargs):
            out = await super().understand(*args)
            out["semantic"].update(
                speech_act="statement",
                intent=utterance,
                objectives=[utterance],
                understanding_status="FINAL",
            )
            return out

    sid = store.session()["id"]
    result = await Engine(store, Echo()).execute(
        sid, Input(audio=audio_url(), boundary="automatic_turn"), Settings()
    )
    assert result["turn"] is None
    assert not store.turns(sid)
    assert not store.rows("SELECT * FROM outbox")
