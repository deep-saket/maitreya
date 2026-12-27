"""Shared bounded dialogue excludes unconfirmed interrupted speech."""

import copy
import json
from types import SimpleNamespace

import pytest
from voice_agent.contracts import Input, Settings
from voice_agent.conversation import recent_dialogue
from voice_agent.foundation import FoundationGateway
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.response.early import EarlyResponsePlanner
from voice_agent.storage import Store
from voice_agent.voice import pcm_wav


def test_recent_dialogue_filters_types_and_keeps_latest_public_messages():
    snapshot = {
        "messages": [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": " Earlier answer. "},
            {"role": "system", "content": "not dialogue"},
            {"role": [], "content": "invalid role"},
            {"role": "user", "content": ["not text"]},
            {"role": "user", "content": " Current question. "},
            {"role": "assistant", "content": ""},
            None,
        ],
        "private_metadata": "never projected",
    }
    before = copy.deepcopy(snapshot)
    assert recent_dialogue(snapshot, message_limit=2) == [
        {"role": "assistant", "content": "Earlier answer."},
        {"role": "user", "content": "Current question."},
    ]
    assert snapshot == before


def test_recent_dialogue_enforces_output_limits_and_redacts_before_clipping():
    messages = [{"role": "user", "content": "x" * 4000} for _ in range(30)]
    result = recent_dialogue(
        {"messages": messages}, message_limit=1000, char_limit=100000
    )
    assert len(result) == 16 and all(len(item["content"]) == 2000 for item in result)
    secret = "gw_abcdefghijklmnop"
    result = recent_dialogue(
        {"messages": [{"role": "user", "content": f"{secret} ordinary"}]},
        char_limit=12,
    )
    assert result == [{"role": "user", "content": "[REDACTED] o"}]
    assert not recent_dialogue({"messages": messages}, message_limit=0)
    assert not recent_dialogue({"messages": messages}, char_limit=-1)
    assert not recent_dialogue({"messages": "not a message sequence"})


@pytest.mark.parametrize("rendered", ["Confirmed opening.", "", None, 42])
def test_interrupted_assistant_never_falls_back_to_unheard_full_answer(rendered):
    snapshot = {
        "messages": [
            {
                "role": "assistant",
                "content": "UNHEARD remainder must not become conversation context.",
                "voice_playback": {
                    "playback_status": "interrupted",
                    "fully_rendered_text": rendered,
                },
            }
        ]
    }
    before = copy.deepcopy(snapshot)
    projected = recent_dialogue(snapshot)
    assert len(projected) == 1 and "UNHEARD" not in projected[0]["content"]
    if rendered == "Confirmed opening.":
        assert projected[0]["content"] == rendered
    else:
        assert "Playback interrupted" in projected[0]["content"]
        assert "no complete phrase" in projected[0]["content"]
    assert snapshot == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile", ["module1_live_final", "module1_pause_confirmation"]
)
async def test_foundation_final_paths_use_only_projected_recent_exchange(profile):
    store = Store(":memory:")
    gateway = FoundationGateway(PromptRegistry(store))
    captured = []

    async def select(*args):
        return {"deployment_id": "pinned"}

    async def request(method, path, body, timeout):
        captured.append(body["request"]["messages"][0]["content"])
        response = (
            {"speech_act": "question", "turn_shape": "single", "objectives": ["Why?"]}
            if profile == "module1_live_final"
            else {"completed": True, "objective": "Why?"}
        )
        return {
            "attempts": [{"deployment_id": "pinned", "message": json.dumps(response)}]
        }

    gateway.select, gateway.request = select, request
    snapshot = {
        "conversation_context": {
            "messages": [
                {"role": "user", "content": "What is LoRA?"},
                {
                    "role": "assistant",
                    "content": "UNHEARD complete answer.",
                    "voice_playback": {
                        "playback_status": "interrupted",
                        "fully_rendered_text": "A low rank adaptation.",
                    },
                },
            ]
        }
    }
    try:
        result = await gateway.understand(
            Input(audio=pcm_wav(bytes(32000)), boundary="automatic_turn"),
            Settings(),
            snapshot,
            profile_override=profile,
        )
        expected = recent_dialogue(snapshot["conversation_context"])
        assert result["context_snapshot"] == {"recent_exchange": expected}
        assert "A low rank adaptation." in captured[0]
        assert "UNHEARD" not in captured[0]
    finally:
        store.db.close()


@pytest.mark.asyncio
async def test_early_response_model_receives_bounded_confirmed_dialogue():
    store = Store(":memory:")
    messages = []

    class Gateway:
        async def text(self, current, **kwargs):
            messages.extend(current)
            return {
                "content": json.dumps(
                    {
                        "kind": "acknowledgment",
                        "text": "I see.",
                        "basis": "heard_request",
                    }
                )
            }

    history = {
        "messages": [
            {"role": "user", "content": "a" * 800},
            {
                "role": "assistant",
                "content": "UNHEARD full answer.",
                "voice_playback": {"playback_status": "interrupted"},
            },
        ]
    }
    planner = EarlyResponsePlanner(
        SimpleNamespace(list=lambda **kwargs: [], result=lambda task_id: None),
        Gateway(),
        PromptRegistry(store),
        lambda session_id: history,
        lambda: Settings().model_dump(),
    )
    try:
        context = planner.snapshot(
            "session",
            draft_id="draft",
            revision=1,
            chunk_id="chunk",
            audio_boundary_ms=1000,
            objective="Why?",
            heard_fragment="Why?",
            route_decisions=[{"route": "GENERAL_CONVERSATION"}],
        )
        assert len(context.conversation_context["messages"][0]["content"]) == 480
        assert (
            "Playback interrupted"
            in context.conversation_context["messages"][1]["content"]
        )
        result = await planner.propose(
            context, valid=lambda: True, emit=lambda *args: None
        )
        assert result.kind == "acknowledgment"
        assert "UNHEARD" not in json.dumps(messages)
        assert "no complete phrase" in json.dumps(messages)
    finally:
        store.db.close()
