"""Automatic detector selection should be safe and remain overridable."""

import pytest
from test_playground_readiness import Gateway, client_for, deployment, inventory


@pytest.fixture
def candidates():
    audio, vad, turn = inventory()
    vad["name"] = "silero-vad-v6"
    turn["name"] = "LiveKit Turn Detector v1.1-mini"
    return [
        audio,
        vad,
        turn,
        deployment(
            "other-vad", "voice_activity_detection", [["audio"]], "speech_intervals"
        ),
        deployment("other-turn", "turn_completion", [["audio"]], "turn_signal"),
    ]


def test_playground_picks_unique_compatible_defaults(candidates):
    client, _ = client_for(Gateway(candidates[::-1]))
    data = client.get("/api/v1/playground/readiness").json()
    assert data["can_start_voice"]
    for role, expected in [("vad", "vad"), ("turn_completion", "turn")]:
        selected = data["roles"][role]
        assert selected["deployment_id"] == expected
        assert selected["configured_deployment_id"] is None
        assert selected["reason"].startswith("Default ")
        assert selected["inference_status"] == "unverified"
        assert len(selected["options"]) == 2


def test_explicit_choices_override_defaults_and_stale_choices_never_fall_back(
    candidates,
):
    client, _ = client_for(Gateway(candidates))
    data = client.get(
        "/api/v1/playground/readiness?vad_deployment_id=other-vad&turn_deployment_id=other-turn"
    ).json()
    assert data["can_start_voice"]
    assert data["roles"]["vad"]["deployment_id"] == "other-vad"
    assert data["roles"]["turn_completion"]["deployment_id"] == "other-turn"
    stale = client.get("/api/v1/playground/readiness?vad_deployment_id=stale").json()
    assert not stale["can_start_voice"]
    assert stale["roles"]["vad"]["status"] == "invalid_configuration"


def test_ineligible_default_uses_lone_compatible_alternative(candidates):
    candidates[1]["registry_ready"] = False
    candidates[2]["modalities"]["outputs"] = ["text"]
    client, _ = client_for(Gateway(candidates))
    data = client.get("/api/v1/playground/readiness").json()
    assert data["can_start_voice"]
    assert data["roles"]["vad"]["deployment_id"] == "other-vad"
    assert data["roles"]["turn_completion"]["deployment_id"] == "other-turn"


def test_two_default_deployments_require_an_explicit_choice(candidates):
    candidates.append({**candidates[2], "deployment_id": "second-livekit"})
    client, _ = client_for(Gateway(candidates))
    data = client.get("/api/v1/playground/readiness").json()
    assert not data["can_start_voice"]
    assert data["roles"]["turn_completion"]["status"] == "ambiguous"
    assert data["roles"]["turn_completion"]["deployment_id"] is None
