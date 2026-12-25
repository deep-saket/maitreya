"""Exact public origin access without relaxing the default loopback boundary."""

import importlib

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect
from voice_agent.backend.security import StudioAccess

backend = importlib.import_module("voice_agent.backend.app")
PUBLIC_ORIGIN = "https://maitreya.example"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "public-access.sqlite"))
    monkeypatch.setenv("STUDIO_EVENT_TRANSPORT", "inprocess")
    policy = StudioAccess(public_origin=PUBLIC_ORIGIN)
    monkeypatch.setattr(backend, "ACCESS_POLICY", policy)
    monkeypatch.setattr(backend, "ORIGINS", policy.origins)
    with TestClient(backend.app, base_url=PUBLIC_ORIGIN) as result:
        yield result


def test_default_policy_keeps_public_access_disabled():
    for policy in (StudioAccess(), StudioAccess(public_origin="")):
        assert PUBLIC_ORIGIN not in policy.origins
        assert not policy.allows_host("maitreya.example", "maitreya.example")
        assert policy.allows_host("localhost", "localhost:8000")
        assert policy.allows_host("127.0.0.1", "127.0.0.1:8000")


@pytest.mark.parametrize(
    "origin",
    [
        "not a URL",
        "http://maitreya.example",
        "https://maitreya.example/path",
        "https://maitreya.example?query=value",
        "https://maitreya.example#fragment",
        "https://name:password@maitreya.example",
        "https://*.example",
    ],
)
def test_invalid_public_origin_is_rejected(origin):
    with pytest.raises(ValidationError):
        StudioAccess(public_origin=origin)


def test_public_authority_and_origin_are_exact():
    policy = StudioAccess(public_origin="https://maitreya.example:8443/")
    assert "https://maitreya.example:8443" in policy.origins
    assert policy.allows_host("maitreya.example", "maitreya.example:8443")
    assert not policy.allows_host("maitreya.example", "maitreya.example")
    assert not policy.allows_host("maitreya.example", "maitreya.example:8000")
    assert not policy.allows_host("maitreya.example.evil", "maitreya.example.evil:8443")
    assert "http://maitreya.example:8443" not in policy.origins
    assert "https://other.example:8443" not in policy.origins


def test_public_http_accepts_configured_host_and_origin(client):
    assert client.get("/api/v1/health").status_code == 200
    result = client.post("/api/v1/sessions", headers={"Origin": PUBLIC_ORIGIN})
    assert result.status_code == 200
    assert result.json()["id"]
    assert (
        client.post(
            "/api/v1/sessions", headers={"Origin": "https://attacker.invalid"}
        ).status_code
        == 403
    )


def test_forwarded_headers_cannot_authorize_an_unrecognized_host(client):
    assert (
        client.get(
            "/api/v1/health",
            headers={
                "Host": "attacker.invalid",
                "X-Forwarded-Host": "maitreya.example",
                "X-Forwarded-Proto": "https",
                "Origin": PUBLIC_ORIGIN,
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/health", headers={"Host": "maitreya.example:8000"}
        ).status_code
        == 403
    )


def test_http_public_host_requires_explicit_configuration(client, monkeypatch):
    policy = StudioAccess()
    monkeypatch.setattr(backend, "ACCESS_POLICY", policy)
    monkeypatch.setattr(backend, "ORIGINS", policy.origins)
    assert client.get("/api/v1/health").status_code == 403
    assert (
        client.get("/api/v1/health", headers={"Host": "localhost:8000"}).status_code
        == 200
    )


def test_all_websocket_routes_accept_configured_public_origin(client):
    sid = client.post("/api/v1/sessions", headers={"Origin": PUBLIC_ORIGIN}).json()[
        "id"
    ]
    with client.websocket_connect(
        "wss://maitreya.example/api/v1/ws/telemetry",
        headers={"Origin": PUBLIC_ORIGIN},
    ) as ws:
        assert ws.receive_json()["type"] == "snapshot"
    with client.websocket_connect(
        f"wss://maitreya.example/api/v1/ws/audio/{sid}",
        headers={"Origin": PUBLIC_ORIGIN},
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
    with client.websocket_connect(
        f"wss://maitreya.example/api/v1/ws/voice/{sid}",
        headers={"Origin": PUBLIC_ORIGIN},
    ) as ws:
        ws.send_json({"type": "invalid"})
        response = ws.receive_json()
        assert response["type"] == "error"
        assert "Expected start message" in response["message"]
    assert client.get("/api/v1/turns").json() == []


@pytest.mark.parametrize("route", ["telemetry", "audio/unused", "voice/unused"])
@pytest.mark.parametrize("origin", [None, "https://attacker.invalid"])
def test_all_websocket_routes_reject_missing_or_unknown_origin(client, route, origin):
    headers = {"Origin": origin} if origin is not None else {}
    with (
        pytest.raises(WebSocketDisconnect) as error,
        client.websocket_connect(
            f"wss://maitreya.example/api/v1/ws/{route}", headers=headers
        ),
    ):
        pytest.fail("A disallowed browser origin reached the WebSocket handler")
    assert error.value.code == 1008


@pytest.mark.parametrize("route", ["telemetry", "audio/unused", "voice/unused"])
def test_websocket_public_access_requires_configuration(client, monkeypatch, route):
    policy = StudioAccess()
    monkeypatch.setattr(backend, "ACCESS_POLICY", policy)
    monkeypatch.setattr(backend, "ORIGINS", policy.origins)
    with (
        pytest.raises(WebSocketDisconnect) as error,
        client.websocket_connect(
            f"wss://maitreya.example/api/v1/ws/{route}",
            headers={"Origin": PUBLIC_ORIGIN},
        ),
    ):
        pytest.fail("An unconfigured public origin reached the WebSocket handler")
    assert error.value.code == 1008


@pytest.mark.parametrize("route", ["telemetry", "audio/unused", "voice/unused"])
def test_websocket_forwarded_headers_cannot_authorize_unknown_host(client, route):
    with (
        pytest.raises(WebSocketDisconnect) as error,
        client.websocket_connect(
            f"wss://attacker.invalid/api/v1/ws/{route}",
            headers={
                "Origin": PUBLIC_ORIGIN,
                "X-Forwarded-Host": "maitreya.example",
            },
        ),
    ):
        pytest.fail("An unrecognized Host reached the WebSocket handler")
    assert error.value.code == 1008
