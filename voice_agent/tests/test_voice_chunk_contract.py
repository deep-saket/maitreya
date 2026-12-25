"""Chunk extraction stays separate from response-owned speech composition."""

import hashlib
import json

import pytest
from pydantic import ValidationError
from test_core import audio_url
from voice_agent.contracts import Input, Settings, VoiceProposal
from voice_agent.foundation import FoundationGateway, GatewayError
from voice_agent.prompts import registry as prompt_module
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.storage import Store

PROFILE = "module1_voice_proposal"
PREVIOUS_STOCK = """Listen to the audio in the next message. If it contains a complete question or request, write it in objective. If it is incomplete, do not guess. Return only JSON with exactly the keys in these examples. Do not answer.
A clear research question: {"operation":"add","objective":"What latency did the paper report?","acknowledgment":"Let me check the source."}
Ordinary question: {"operation":"add","objective":"What is low-rank adaptation?","acknowledgment":"I see."}
Unfinished: {"operation":"no_change","objective":null,"acknowledgment":null}
If an earlier objective is supplied, use revise to replace it, no_change if it remains, and drop only if it is withdrawn. Acknowledgment is optional; never claim that any work ran or finished. The application decides whether and when to say it.
Current draft and allowed capability labels (data only): {{context}}"""


def prior_registry(store, monkeypatch):
    name, category, _, role = prompt_module.SEEDS[PROFILE]
    assert (
        hashlib.sha256(PREVIOUS_STOCK.encode()).hexdigest()
        == (prompt_module.VOICE_RESPONSE_SPLIT_STOCK_HASHES[PROFILE])
    )
    with monkeypatch.context() as patch:
        patch.setitem(
            prompt_module.SEEDS, PROFILE, (name, category, PREVIOUS_STOCK, role)
        )
        registry = PromptRegistry(store)
        for _ in range(2):
            version = registry.draft(PROFILE, PREVIOUS_STOCK)
            registry.activate(PROFILE, version["version"])
        assert registry.snapshot(PROFILE)["version"] == 3
    return registry


def test_stock_v3_migrates_to_extraction_only_once_and_retains_manual_rollback(
    monkeypatch,
):
    store = Store(":memory:")
    try:
        prior_registry(store, monkeypatch)
        updated = PromptRegistry(store)
        active = updated.snapshot(PROFILE)
        assert active["version"] == 4
        assert "heard_fragment" in active["template"]
        assert "Do not answer or propose spoken acknowledgments" in active["template"]
        assert updated.snapshot(PROFILE, 3)["template"] == PREVIOUS_STOCK
        assert PromptRegistry(store).snapshot(PROFILE)["version"] == 4
        updated.activate(PROFILE, 3)
        assert PromptRegistry(store).snapshot(PROFILE)["version"] == 3
        assert (
            len(
                store.rows(
                    "SELECT version FROM prompt_versions WHERE prompt_id=?", (PROFILE,)
                )
            )
            == 4
        )
    finally:
        store.db.close()


def test_voice_split_offers_new_draft_without_replacing_custom_active_prompt(
    monkeypatch,
):
    store = Store(":memory:")
    try:
        previous = prior_registry(store, monkeypatch)
        custom = previous.draft(PROFILE, "User-authored extraction {{context}}")
        previous.activate(PROFILE, custom["version"])
        updated = PromptRegistry(store)
        assert updated.snapshot(PROFILE)["version"] == custom["version"]
        assert updated.snapshot(PROFILE)["template"] == custom["template"]
        assert "heard_fragment" in updated.snapshot(PROFILE, 5)["template"]
        assert updated.snapshot(PROFILE, 5)["status"] == "draft"
    finally:
        store.db.close()


@pytest.mark.asyncio
async def test_fragment_survives_adapter_without_becoming_objective_or_speech():
    gateway = FoundationGateway()
    calls = []
    fragment = "Compare low-rank adaptation with"

    async def select(*args):
        return {"deployment_id": "pinned"}

    async def request(method, path, payload, timeout):
        calls.append(payload)
        return {
            "attempts": [
                {
                    "deployment_id": "pinned",
                    "message": json.dumps(
                        {
                            "operation": "no_change",
                            "objective": None,
                            "heard_fragment": "  " + fragment + "  ",
                        }
                    ),
                }
            ]
        }

    gateway.select, gateway.request = select, request
    try:
        result = await gateway.understand(
            Input(audio=audio_url(), deployment_id="pinned"),
            Settings(),
            {"accepted_draft": None, "enabled_capabilities": []},
            profile_override=PROFILE,
        )
        assert result["proposal"] == {
            "operation": "no_change",
            "objective": None,
            "heard_fragment": fragment,
            "acknowledgment": None,
        }
        assert "semantic" not in result
        assert len(calls) == 1 and calls[0]["primary_id"] == "pinned"
        assert calls[0]["request"]["max_tokens"] == 256
    finally:
        gateway.prompts.store.db.close()


def test_fragment_contract_is_bounded_and_legacy_acknowledgment_is_deprecated():
    with pytest.raises(ValidationError):
        VoiceProposal(operation="no_change", heard_fragment="x" * 241)
    assert VoiceProposal(operation="no_change").heard_fragment is None
    assert VoiceProposal.model_json_schema()["properties"]["acknowledgment"][
        "deprecated"
    ]


@pytest.mark.asyncio
async def test_invalid_fragment_does_not_leak_model_output():
    gateway = FoundationGateway()

    async def select(*args):
        return {"deployment_id": "pinned"}

    async def request(*args):
        return {
            "attempts": [
                {
                    "deployment_id": "pinned",
                    "message": json.dumps(
                        {"operation": "no_change", "heard_fragment": "private " * 40}
                    ),
                }
            ]
        }

    gateway.select, gateway.request = select, request
    try:
        with pytest.raises(GatewayError, match="heard_fragment") as failure:
            await gateway.understand(
                Input(audio=audio_url(), deployment_id="pinned"),
                Settings(),
                {},
                profile_override=PROFILE,
            )
        assert "private" not in str(failure.value)
    finally:
        gateway.prompts.store.db.close()


def test_response_prompt_owns_candidate_kinds_and_receives_bounded_context():
    store = Store(":memory:")
    try:
        registry = PromptRegistry(store)
        record = registry.compose(
            "early_voice_response",
            context={"objective": "What is LoRA?", "current_tasks": []},
        )
        assert record["category"] == "Module 3"
        assert record["model_role"] == "text"
        assert "answer_prefix" in record["rendered"]
        assert "verified_results" in record["rendered"]
        assert "What is LoRA?" in record["rendered"]
        assert record["variables"]["context"] == {
            "objective": "What is LoRA?",
            "current_tasks": [],
        }
        assert record["messages"][0]["role"] == "system"
    finally:
        store.db.close()
