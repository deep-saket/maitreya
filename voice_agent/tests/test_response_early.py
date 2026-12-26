import asyncio
import json
from types import SimpleNamespace

import pytest
from voice_agent.contracts import Settings
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.response import early
from voice_agent.response.early import EarlyResponsePlanner
from voice_agent.response.schemas import EarlyResponseContext, EarlySpeechCandidate
from voice_agent.storage import Store


def context(**updates):
    return EarlyResponseContext(
        **{
            "session_id": "session",
            "draft_id": "draft",
            "chunk_id": "chunk",
            "turn_revision": 1,
            "audio_boundary_ms": 1500,
            "objective": "What is LoRA?",
            "heard_fragment": "What is LoRA?",
            "route_decisions": [{"route": "GENERAL_CONVERSATION"}],
            "configuration": Settings(text_deployment_id="pinned").model_dump(),
            **updates,
        }
    )


class Gateway:
    def __init__(self, candidate):
        self.candidate = candidate
        self.messages = []

    async def text(self, messages, deployment_id=None, settings=None):
        assert deployment_id == "pinned"
        Settings.model_validate(settings)
        assert all(isinstance(item["content"], str) for item in messages)
        self.messages = messages
        return {
            "content": json.dumps(self.candidate),
            "model_identifier": "fixture",
            "model": {"deployment_id": "pinned"},
        }


def planner(gateway, store):
    return EarlyResponsePlanner(
        SimpleNamespace(list=lambda **kwargs: [], result=lambda task_id: None),
        gateway,
        PromptRegistry(store),
        lambda sid: {"messages": []},
        lambda: Settings(text_deployment_id="pinned").model_dump(),
    )


@pytest.mark.asyncio
async def test_response_layer_proposes_from_text_context_with_pinned_model():
    store = Store(":memory:")
    gateway = Gateway(
        {
            "kind": "answer_prefix",
            "text": "LoRA means Low-Rank Adaptation.",
            "basis": "model_knowledge",
        }
    )
    events = []
    try:
        result = await planner(gateway, store).propose(
            context(),
            valid=lambda: True,
            emit=lambda kind, payload: events.append((kind, payload)),
        )
        assert result.kind == "answer_prefix"
        assert [kind for kind, _ in events] == [
            "VOICE_RESPONSE_CONTEXT",
            "VOICE_EARLY_SPEECH_PROPOSED",
            "VOICE_EARLY_SPEECH_DECISION",
        ]
        assert events[-1][1]["decision"] == "accepted"
        assert events[1][1]["model"]["deployment_id"] == "pinned"
        assert "What is LoRA?" in gateway.messages[0]["content"]
        assert not store.turns() and not store.rows("SELECT * FROM outbox")
    finally:
        store.db.close()


@pytest.mark.asyncio
async def test_empty_chunk_context_is_visible_without_another_model_call():
    store = Store(":memory:")
    gateway = Gateway({})
    events = []
    try:
        result = await planner(gateway, store).propose(
            context(objective=None, heard_fragment=None),
            valid=lambda: True,
            emit=lambda kind, payload: events.append((kind, payload)),
        )
        assert result is None and not gateway.messages
        assert events[0][0] == "VOICE_RESPONSE_CONTEXT"
        assert events[-1][1]["decision"] == "none"
    finally:
        store.db.close()


@pytest.mark.parametrize(
    "candidate, changes",
    [
        (
            {
                "kind": "answer_prefix",
                "text": "LoRA is a technique.",
                "basis": "model_knowledge",
            },
            {"objective": None},
        ),
        (
            {
                "kind": "answer_prefix",
                "text": "I’m fetching details.",
                "basis": "model_knowledge",
            },
            {},
        ),
        (
            {
                "kind": "answer_prefix",
                "text": "LoRA is a technique.",
                "basis": "model_knowledge",
            },
            {"route_decisions": [{"route": "SUPPORTED_TASK"}]},
        ),
        (
            {
                "kind": "progress",
                "text": "I’m checking a source.",
                "basis": "task_state",
            },
            {},
        ),
        (
            {
                "kind": "progress",
                "text": "I found a possible match.",
                "basis": "task_state",
            },
            {"handoff": {"status": "running"}},
        ),
        (
            {"kind": "progress", "text": "I booked it.", "basis": "task_state"},
            {"handoff": {"status": "ready"}},
        ),
        (
            {
                "kind": "acknowledgment",
                "text": "I transferred the money.",
                "basis": "heard_request",
            },
            {},
        ),
        (
            {
                "kind": "answer_prefix",
                "text": "An unrelated answer.",
                "basis": "verified_result",
            },
            {
                "handoff": {
                    "status": "ready",
                    "output": {"verified": True, "answer": "A different answer."},
                }
            },
        ),
    ],
)
def test_unsupported_or_unfounded_early_speech_is_rejected(candidate, changes):
    assert EarlyResponsePlanner.rejection(
        EarlySpeechCandidate(**candidate), context(**changes)
    )


def test_incomplete_chunk_can_acknowledge_and_verified_answer_keeps_its_basis():
    ack = EarlySpeechCandidate(
        kind="acknowledgment", text="I see.", basis="heard_request"
    )
    assert EarlyResponsePlanner.rejection(ack, context(objective=None)) is None
    prefix = EarlySpeechCandidate(
        kind="answer_prefix",
        text="Reported latency was 160 ms.",
        basis="verified_result",
    )
    source = context(
        route_decisions=[{"route": "SUPPORTED_TASK"}],
        handoff={
            "status": "ready",
            "output": {
                "verified": True,
                "answer": "Reported latency was 160 ms. It was theoretical.",
            },
        },
    )
    assert EarlyResponsePlanner.rejection(prefix, source) is None


def test_unresolved_placeholder_is_not_spoken_as_a_fact():
    candidate = EarlySpeechCandidate(
        kind="answer_prefix",
        text="LOMP is used in [context not provided].",
        basis="model_knowledge",
    )
    assert (
        EarlyResponsePlanner.rejection(candidate, context())
        == "speech contains an unresolved placeholder"
    )


@pytest.mark.asyncio
async def test_late_result_and_cancelled_or_stalled_model_do_not_publish(monkeypatch):
    store = Store(":memory:")
    current = True

    class LateGateway(Gateway):
        async def text(self, *args, **kwargs):
            nonlocal current
            current = False
            return await super().text(*args, **kwargs)

    gateway = LateGateway(
        {"kind": "acknowledgment", "text": "Sure.", "basis": "heard_request"}
    )
    events = []
    try:
        p = planner(gateway, store)
        assert (
            await p.propose(
                context(),
                valid=lambda: current,
                emit=lambda k, v: events.append((k, v)),
            )
            is None
        )
        assert events[-1][1]["decision"] == "cancelled"

        class SlowGateway:
            async def text(self, *args, **kwargs):
                await asyncio.Event().wait()

        p.gateway = SlowGateway()
        monkeypatch.setattr(early, "EARLY_RESPONSE_TIMEOUT", 0.02)
        assert (
            await p.propose(
                context(), valid=lambda: True, emit=lambda k, v: events.append((k, v))
            )
            is None
        )
        assert events[-1][1]["decision"] == "rejected"
        task = asyncio.create_task(
            p.propose(
                context(), valid=lambda: True, emit=lambda k, v: events.append((k, v))
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert events[-1][1]["decision"] == "cancelled"
    finally:
        store.db.close()


def test_each_chunk_snapshots_only_this_sessions_current_task_state():
    store = Store(":memory:")
    calls = []
    task = SimpleNamespace(
        task_id="task", request_id="request", status="RUNNING", capability_id="lookup"
    )

    def tasks(*, session_id):
        calls.append(session_id)
        return [task]

    try:
        p = planner(Gateway({}), store)
        p.repository.list = tasks
        first = p.snapshot(
            "session",
            draft_id="draft",
            revision=1,
            chunk_id="one",
            audio_boundary_ms=1000,
            objective="Find a source",
            heard_fragment=None,
            route_decisions=[],
        )
        task.status = "COMPLETED"
        second = p.snapshot(
            "session",
            draft_id="draft",
            revision=1,
            chunk_id="two",
            audio_boundary_ms=2000,
            objective="Find a source",
            heard_fragment=None,
            route_decisions=[],
        )
        assert calls == ["session", "session"]
        assert first.current_tasks[0]["status"] == "RUNNING"
        assert second.current_tasks[0]["status"] == "COMPLETED"
        assert first.chunk_id != second.chunk_id
    finally:
        store.db.close()
