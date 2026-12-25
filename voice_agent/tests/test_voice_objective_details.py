"""Voice prompt parse and startup-version behavior."""

import json

import pytest
from voice_agent.contracts import Input, Settings
from voice_agent.foundation import FoundationGateway
from voice_agent.prompts.registry import SEEDS, VOICE_LEGACY_SEED_HASHES, PromptRegistry
from voice_agent.storage import Store
from voice_agent.voice import pcm_wav


async def interpret(payload, profile, context=None):
    gateway = FoundationGateway()

    async def select(*args):
        return {"deployment_id": "test-dgx"}

    async def request(method, path, body, timeout):
        assert path == "/v1/console/runs"
        assert body["primary_id"] == "test-dgx"
        if profile == "module1_voice_proposal":
            prompt = body["request"]["messages"][0]["content"]
            assert "If it is incomplete, do not guess" in prompt
            assert "The application decides whether and when to say it" in prompt
        if profile in {"module1_pause_confirmation", "module1_live_final"} and context:
            prompt = body["request"]["messages"][0]["content"]
            assert "Two plus two equals four." in prompt
            assert "resolve a uniquely clear reference" in prompt
            assert "Do not include past requests" in prompt
        return {
            "attempts": [{"deployment_id": "test-dgx", "message": json.dumps(payload)}]
        }

    gateway.select, gateway.request = select, request
    return await gateway.understand(
        Input(audio=pcm_wav(bytes(32000)), boundary="automatic_turn"),
        Settings(),
        context or {},
        profile_override=profile,
    )


DETAILS = {
    "entities": {"destination": "Mumbai"},
    "parameters": {"departure_after": "6 pm"},
    "constraints": ["under 2,000 rupees"],
    "dependencies": ["Check the departing trains before comparing prices"],
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile, decision",
    [
        ("module1_live_final", {"speech_act": "request", "turn_shape": "addition"}),
        ("module1_pause_confirmation", {"completed": True}),
    ],
)
async def test_both_voice_paths_preserve_supported_details_and_multiple_objectives(
    profile, decision
):
    objectives = ["Find trains to Mumbai after 6 pm", "Compare prices"]
    result = await interpret({**decision, "objectives": objectives, **DETAILS}, profile)
    semantic = result["semantic"]
    assert semantic["objectives"] == objectives
    assert semantic["intent"] == "; ".join(objectives)
    assert semantic["understanding_status"] == "FINAL"
    assert {k: semantic[k] for k in DETAILS} == DETAILS


@pytest.mark.asyncio
async def test_pause_accepts_legacy_singular_objective_and_omitted_metadata():
    result = await interpret(
        {"completed": True, "objective": "  Compare prices  "},
        "module1_pause_confirmation",
    )
    assert result["semantic"]["objectives"] == ["Compare prices"]
    assert result["semantic"]["entities"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile, decision",
    [
        ("module1_live_final", {"speech_act": "incomplete", "turn_shape": "single"}),
        ("module1_pause_confirmation", {"completed": False}),
    ],
)
async def test_incomplete_request_drops_details_and_objectives(profile, decision):
    result = await interpret(
        {**decision, "objectives": ["Find trains"], **DETAILS}, profile
    )
    semantic = result["semantic"]
    assert semantic["objectives"] == []
    assert semantic["intent"] == ""
    assert semantic["understanding_status"] == "PROVISIONAL"
    assert all(not semantic[key] for key in DETAILS)


@pytest.mark.asyncio
async def test_corrective_truncation_drops_unattributed_carryover_details():
    result = await interpret(
        {
            "speech_act": "question",
            "turn_shape": "correction",
            "objectives": ["Find trains to Mumbai", "What is LiveKit?"],
            **DETAILS,
        },
        "module1_live_final",
    )
    semantic = result["semantic"]
    assert semantic["objectives"] == ["What is LiveKit?"]
    assert all(not semantic[key] for key in DETAILS)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "context, suggested, expected",
    [
        ({}, "Sure.", None),
        ({"acknowledgment_eligible": False}, "Sure.", None),
        ({"acknowledgment_eligible": "true"}, "Sure.", None),
        ({"acknowledgment_eligible": True}, "Sure.", "Sure."),
        ({"acknowledgment_eligible": True}, "I booked it.", None),
        ({"preliminary_line_allowed": True}, "I see.", "I see."),
        (
            {"preliminary_line_allowed": True},
            "Let me check the source.",
            "Let me check the source.",
        ),
        ({"preliminary_line_allowed": True}, "I'll book your flight.", None),
    ],
)
async def test_filler_proposal_requires_pause_eligibility_and_neutral_wording(
    context, suggested, expected
):
    result = await interpret(
        {"operation": "no_change", "objective": None, "acknowledgment": suggested},
        "module1_voice_proposal",
        context,
    )
    assert result["proposal"]["acknowledgment"] == expected
    assert json.loads(result["raw_output"])["acknowledgment"] == suggested


@pytest.mark.parametrize("profile", VOICE_LEGACY_SEED_HASHES)
def test_stock_prompt_upgrades_once_without_replacing_user_versions(profile):
    store = Store(":memory:")
    try:
        registry = PromptRegistry(store)
        assert registry.snapshot(profile)["template"] == SEEDS[profile][2]
        store.write(
            "UPDATE prompt_versions SET template='legacy {{context}}', content_hash=? WHERE prompt_id=? AND version=1",
            (VOICE_LEGACY_SEED_HASHES[profile], profile),
        )
        upgraded = PromptRegistry(store)
        assert upgraded.snapshot(profile)["version"] == 2
        assert upgraded.snapshot(profile, 1)["template"] == "legacy {{context}}"
        assert upgraded.snapshot(profile)["template"] == SEEDS[profile][2]
        custom = upgraded.draft(profile, "User edit {{context}}")
        upgraded.activate(profile, custom["version"])
        assert PromptRegistry(store).snapshot(profile)["version"] == custom["version"]
    finally:
        store.db.close()


def test_stock_upgrade_preserves_inactive_user_draft_and_manual_rollback():
    profile = "module1_pause_confirmation"
    store = Store(":memory:")
    try:
        registry = PromptRegistry(store)
        store.write(
            "UPDATE prompt_versions SET template='legacy {{context}}', content_hash=? WHERE prompt_id=? AND version=1",
            (VOICE_LEGACY_SEED_HASHES[profile], profile),
        )
        registry.draft(profile, "User edit {{context}}")
        upgraded = PromptRegistry(store)
        assert upgraded.snapshot(profile)["version"] == 3
        assert upgraded.snapshot(profile, 2)["template"] == "User edit {{context}}"
        assert upgraded.snapshot(profile, 2)["status"] == "draft"
        assert upgraded.snapshot(profile, 3)["template"] == SEEDS[profile][2]
        upgraded.activate(profile, 1)
        assert PromptRegistry(store).snapshot(profile)["version"] == 1
        assert store.rows(
            "SELECT COUNT(*) AS n FROM prompt_versions WHERE prompt_id=?", (profile,)
        ) == [{"n": 3}]
    finally:
        store.db.close()


def test_custom_active_prompt_remains_active_during_upgrade():
    profile = "module1_live_final"
    store = Store(":memory:")
    try:
        registry = PromptRegistry(store)
        store.write(
            "UPDATE prompt_versions SET template='legacy {{context}}', content_hash=? WHERE prompt_id=? AND version=1",
            (VOICE_LEGACY_SEED_HASHES[profile], profile),
        )
        draft = registry.draft(profile, "User edit {{context}}")
        registry.activate(profile, draft["version"])
        upgraded = PromptRegistry(store)
        assert upgraded.snapshot(profile)["version"] == 2
        assert upgraded.snapshot(profile)["template"] == "User edit {{context}}"
        assert upgraded.snapshot(profile, 3)["status"] == "draft"
    finally:
        store.db.close()


@pytest.mark.asyncio
async def test_field_mixup_is_repaired_only_for_one_objective():
    fixture = {
        "turn_shape": "question",
        "speech_act": "question",
        "objectives": ["What is LoRA?"],
    }
    result = await interpret(fixture, "module1_live_final")
    assert result["semantic"]["objectives"] == ["What is LoRA?"]
    assert result["semantic"]["understanding_status"] == "FINAL"
    from voice_agent.foundation import GatewayError

    with pytest.raises(GatewayError, match="turn_shape"):
        await interpret(
            {**fixture, "objectives": ["What is LoRA?", "What is quantization?"]},
            "module1_live_final",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile,decision",
    [
        ("module1_pause_confirmation", {"completed": True}),
        ("module1_live_final", {"speech_act": "question", "turn_shape": "single"}),
    ],
)
async def test_voice_followup_context_on_both_paths(profile, decision):
    context = {
        "conversation_context": {
            "messages": [
                {"role": "user", "content": "What is two plus two?"},
                {"role": "assistant", "content": "Two plus two equals four."},
            ]
        }
    }
    result = await interpret(
        {**decision, "objectives": ["What is four times three?"]}, profile, context
    )
    assert result["semantic"]["objectives"] == ["What is four times three?"]
