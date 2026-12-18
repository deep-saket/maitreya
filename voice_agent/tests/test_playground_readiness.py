"""Readiness checks use registry fixtures, never pretend to perform inference."""

from copy import deepcopy

from fastapi import FastAPI
from fastapi.testclient import TestClient
from voice_agent.backend.playground_readiness import router
from voice_agent.contracts import Settings
from voice_agent.foundation import GatewayError


def deployment(id, capability="chat", inputs=None, output="text", **overrides):
    return {
        "name": "Fixture " + id,
        "model_id": "model-" + id,
        "deployment_id": id,
        "registry_ready": True,
        "status": "unknown",
        "capabilities": [capability],
        "modalities": {"inputs": inputs or [["text", "audio"]], "outputs": [output]},
        **overrides,
    }


def inventory():
    return [
        deployment("audio"),
        deployment("vad", "voice_activity_detection", [["audio"]], "speech_intervals"),
        deployment("turn", "turn_completion", [["audio"]], "turn_signal"),
    ]


class Gateway:
    def __init__(self, models=None, error=None):
        self.models = models if models is not None else inventory()
        self.error = error
        self.discover_calls = 0

    async def discover(self):
        self.discover_calls += 1
        if self.error:
            raise self.error
        return deepcopy(self.models)

    async def text(self, *args, **kwargs):
        raise AssertionError("Readiness must not run text inference")

    async def understand(self, *args, **kwargs):
        raise AssertionError("Readiness must not run understanding")

    async def speech(self, *args, **kwargs):
        raise AssertionError("Readiness must not run speech inference")


class Runtime:
    def __init__(self, settings, connected=False):
        self.settings = settings
        self.connected = connected
        self.status_calls = 0

    def get_settings(self):
        return self.settings

    async def status(self):
        self.status_calls += 1
        return {"connected": self.connected}


def client_for(gateway=None, settings=None, connected=False):
    app = FastAPI()
    app.state.gateway = gateway or Gateway()
    app.state.event_runtime = Runtime(
        settings or Settings(event_transport="inprocess"), connected
    )
    app.include_router(router)
    return TestClient(app), app


def test_uniquely_compatible_roles_are_read_only_and_unverified():
    client, app = client_for()
    before = app.state.event_runtime.settings.model_dump()
    response = client.get("/api/v1/playground/readiness")
    assert response.status_code == 200
    data = response.json()
    assert data["gateway"]["status"] == "connected"
    assert data["gateway"]["registry_count"] == 3
    assert data["can_start_voice"] and data["can_start_text"]
    assert not data["inference_tested_by_this_check"]
    assert data["blocking_reasons"] == []
    assert {role["selection"] for role in data["roles"].values()} == {"unique"}
    assert {role["inference_status"] for role in data["roles"].values()} == {
        "unverified"
    }
    assert app.state.gateway.discover_calls == 1
    assert app.state.event_runtime.status_calls == 0
    assert app.state.event_runtime.settings.model_dump() == before


def test_gateway_failure_explains_empty_options_and_never_claims_ready():
    gateway = Gateway(error=GatewayError("Gateway authentication failed."))
    client, _ = client_for(gateway)
    data = client.get("/api/v1/playground/readiness").json()
    assert data["gateway"]["status"] == "unavailable"
    assert data["gateway"]["reason"] == "Gateway authentication failed."
    assert not data["can_start_voice"] and not data["can_start_text"]
    for role in data["roles"].values():
        assert role["status"] == "gateway_unavailable"
        assert role["options"] == []
        assert role["deployment_id"] is None
        assert role["inference_status"] == "not_checked"


def test_ambiguous_registry_requires_an_exact_choice_without_mutating_settings():
    gateway = Gateway(inventory() + [deployment("second", inputs=[["text"]])])
    client, app = client_for(gateway)
    data = client.get("/api/v1/playground/readiness").json()
    assert data["roles"]["audio_understanding"]["status"] == "ready"
    assert data["roles"]["text_response"]["status"] == "ambiguous"
    assert not data["can_start_voice"]
    chosen = client.get("/api/v1/playground/readiness?text_deployment_id=second").json()
    assert chosen["can_start_voice"]
    assert chosen["roles"]["text_response"]["deployment_id"] == "second"
    assert chosen["roles"]["text_response"]["selection"] == "configured"
    assert app.state.event_runtime.settings.text_deployment_id is None


def test_stale_configured_identity_is_not_silently_replaced():
    client, _ = client_for(
        settings=Settings(event_transport="inprocess", deployment_id="gone")
    )
    data = client.get("/api/v1/playground/readiness").json()
    role = data["roles"]["audio_understanding"]
    assert role["status"] == "invalid_configuration"
    assert role["deployment_id"] is None
    assert role["options"][0]["deployment_id"] == "audio"
    assert not data["can_start_voice"]
    explicit = client.get(
        "/api/v1/playground/readiness?audio_deployment_id=audio"
    ).json()
    assert explicit["can_start_voice"]


def test_capability_and_modality_checks_never_depend_on_model_names():
    records = [
        deployment("audio", name="Silero Gemma LiveKit", inputs=[["text"]]),
        deployment("vad", "voice_activity_detection", [["audio"]], "text"),
        deployment(
            "turn", "turn_completion", [["audio"]], "turn_signal", registry_ready=False
        ),
    ]
    client, _ = client_for(Gateway(records))
    data = client.get("/api/v1/playground/readiness").json()
    assert data["roles"]["audio_understanding"]["status"] == "missing"
    assert data["roles"]["vad"]["status"] == "missing"
    assert data["roles"]["turn_completion"]["status"] == "missing"
    assert data["can_start_text"] and not data["can_start_voice"]


def test_successful_text_call_does_not_verify_audio_or_understanding_roles():
    records = inventory()
    records[0].update(status="available", verification={"kind": "text generation"})
    client, _ = client_for(Gateway(records))
    data = client.get("/api/v1/playground/readiness").json()
    assert data["roles"]["text_response"]["inference_status"] == "verified"
    assert data["roles"]["audio_understanding"]["inference_status"] == "unverified"
    assert data["roles"]["text_understanding"]["inference_status"] == "unverified"
    assert not data["inference_tested_by_this_check"]


def test_unavailable_redis_is_an_explicit_response_pipeline_blocker():
    client, app = client_for(settings=Settings(event_transport="redis"))
    data = client.get("/api/v1/playground/readiness").json()
    assert data["coordination"]["status"] == "unavailable"
    assert all(role["status"] == "ready" for role in data["roles"].values())
    assert not data["can_start_voice"] and not data["can_start_text"]
    assert "task responses otherwise remain pending" in data["blocking_reasons"][-1]
    assert app.state.event_runtime.settings.event_transport == "redis"
    assert app.state.event_runtime.status_calls == 1


def test_connected_redis_and_invalid_query_contract():
    client, _ = client_for(settings=Settings(event_transport="redis"), connected=True)
    data = client.get("/api/v1/playground/readiness").json()
    assert data["coordination"]["status"] == "ready" and data["can_start_voice"]
    assert (
        client.get("/api/v1/playground/readiness?vad_deployment_id=").status_code == 422
    )


def test_malformed_modality_metadata_never_enables_a_role_or_crashes():
    record = deployment("broken", modalities={"inputs": [None], "outputs": ["text"]})
    client, _ = client_for(Gateway([record]))
    response = client.get("/api/v1/playground/readiness")
    assert response.status_code == 200
    assert response.json()["gateway"]["status"] == "connected"
    assert response.json()["roles"]["audio_understanding"]["status"] == "missing"
    assert not response.json()["can_start_voice"]
