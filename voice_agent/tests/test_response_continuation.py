"""Continuation depends on exact browser receipts, never generated/scheduled text."""

from types import SimpleNamespace

import pytest
from voice_agent.orchestration.schemas import ObjectiveDecision
from voice_agent.orchestration.task_repository import TaskRepository
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.response.context import (
    confirmed_early_prefix,
    early_speech_context,
    spoken_continuation,
)
from voice_agent.response.coordinator import (
    ResponseCoordinator,
    _early_continuation_messages,
)
from voice_agent.storage import Store, now, uid

PREFIX = "LoRA stands for Low-Rank Adaptation."
ANSWER = PREFIX + " It adapts a model using small trainable updates."


@pytest.fixture
def records():
    store = Store(":memory:")
    repository = TaskRepository(store)
    session_id = store.session()["id"]
    trace_id = uid()
    store.write(
        "INSERT INTO traces VALUES(?,?,?,?,?,?,?)",
        (trace_id, session_id, "trace-request", "{}", "{}", now(), "completed"),
    )
    store.write(
        "INSERT INTO turns VALUES(?,?,?,?,?)",
        ("turn", session_id, trace_id, 3, "{}"),
    )
    result = SimpleNamespace(
        store=store, repository=repository, session_id=session_id, trace_id=trace_id
    )
    yield result
    store.db.close()


def event(records, kind="VOICE_BROWSER_PLAYBACK_PROGRESS", **updates):
    state = {
        "call_draft_id": "draft",
        "turn_revision": 3,
        "chunk_id": "chunk",
        "audio_kind": "progress",
        "progress_kind": "answer_prefix",
        "playback_id": uid(),
        "playback_status": "completed",
        "played_ms": 900,
        "queued_ms": 0,
        "fully_rendered_text": PREFIX,
        "partial_phrase": False,
        **updates,
    }
    records.store.event(
        {
            "event_id": uid(),
            "trace_id": records.trace_id,
            "event_type": kind,
            "turn_revision": state["turn_revision"],
            "state_after": state,
        }
    )


def test_generated_and_scheduled_prefix_do_not_prove_playback(records):
    event(
        records,
        "VOICE_EARLY_SPEECH_PROPOSED",
        speech_candidate={"kind": "answer_prefix", "text": PREFIX},
    )
    event(records, "VOICE_BROWSER_AUDIO_SCHEDULED")
    context = early_speech_context(records.repository, records.session_id, "draft", 3)
    assert context["generated_prefixes"] == [{"chunk_id": "chunk", "text": PREFIX}]
    assert context["playback_receipts"] == []
    assert context["confirmed_prefix"] == ""


def test_playback_scope_filters_before_bounded_scan(records):
    event(records)
    for index in range(40):
        event(records, call_draft_id="other-draft", fully_rendered_text=str(index))
    event(records, turn_revision=4, fully_rendered_text="Newer revision.")
    other = records.store.session()["id"]
    other_trace = uid()
    records.store.write(
        "INSERT INTO traces VALUES(?,?,?,?,?,?,?)",
        (other_trace, other, "other-request", "{}", "{}", now(), "completed"),
    )
    event(
        SimpleNamespace(store=records.store, trace_id=other_trace),
        fully_rendered_text="Other session.",
    )
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", 3)
        == PREFIX
    )
    assert confirmed_early_prefix(records.repository, records.session_id, None, 3) == ""
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", None)
        == ""
    )


def test_interruption_keeps_only_complete_rendered_phrase(records):
    event(
        records,
        playback_status="interrupted",
        played_ms=300,
        queued_ms=600,
        fully_rendered_text="",
        partial_phrase=True,
    )
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", 3) == ""
    )
    event(records, playback_status="interrupted", queued_ms=100)
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", 3)
        == PREFIX
    )


def test_non_prefix_audio_and_nonpositive_receipt_do_not_advance(records):
    event(records, audio_kind="reply", progress_kind=None)
    event(records, played_ms=0)
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", 3) == ""
    )


def test_latest_confirmed_prefix_is_not_concatenated(records):
    event(records)
    event(records, audio_kind="answer_prefix", fully_rendered_text="A later phrase.")
    assert (
        confirmed_early_prefix(records.repository, records.session_id, "draft", 3)
        == "A later phrase."
    )


def test_continuation_preserves_custom_prompt_and_complete_written_answer():
    messages = [{"role": "system", "content": "Custom response instructions."}]
    result = _early_continuation_messages(messages, PREFIX)
    assert result[0]["content"].startswith(messages[0]["content"])
    assert "complete standalone written answer" in result[0]["content"]
    assert "start with it verbatim" in result[0]["content"]
    assert "correct it explicitly" in result[0]["content"]
    assert messages == [{"role": "system", "content": "Custom response instructions."}]
    assert _early_continuation_messages(messages, "") == messages


@pytest.mark.parametrize(
    "full_text, prefix, expected",
    [
        (ANSWER, PREFIX, "It adapts a model using small trainable updates."),
        (PREFIX + "\n\nMore detail.", PREFIX, "More detail."),
        (PREFIX, PREFIX, ""),
        (ANSWER, "", ANSWER),
        ("LoRA is a method.", "Lo", "LoRA is a method."),
        ("Correction: " + PREFIX, PREFIX, "Correction: " + PREFIX),
        (
            PREFIX + "However, that needs correcting.",
            PREFIX,
            PREFIX + "However, that needs correcting.",
        ),
        (
            "Actually, LoRA means something else here.",
            PREFIX,
            "Actually, LoRA means something else here.",
        ),
    ],
)
def test_spoken_continuation_requires_exact_complete_leading_prefix(
    full_text, prefix, expected
):
    assert spoken_continuation(full_text, prefix) == expected


@pytest.mark.asyncio
async def test_final_writer_uses_confirmed_prefix_without_truncating_record(records):
    event(records)

    class Gateway:
        messages = None

        async def text(self, messages, **kwargs):
            self.messages = messages
            return {"content": ANSWER, "model_identifier": "fixture"}

    gateway = Gateway()
    prompts = PromptRegistry(records.store)
    coordinator = ResponseCoordinator(records.repository, gateway, prompts)
    request = {
        "request_id": "final-request",
        "session_id": records.session_id,
        "turn_id": "turn",
        "turn_revision": 3,
        "response_epoch": 0,
        "input_mode": "audio",
        "call_draft_id": "draft",
        "semantic": {"objectives": ["What is LoRA?"]},
    }
    decision = ObjectiveDecision(
        objective_id="objective", text="What is LoRA?", route="GENERAL_CONVERSATION"
    )
    result = await coordinator.generate(request, [decision], [])
    assert result.text_content == ANSWER
    assert result.context_snapshot["early_speech"]["confirmed_prefix"] == PREFIX
    assert "start with it verbatim" in gateway.messages[0]["content"]
    assert "What is LoRA?" == gateway.messages[-1]["content"]
    replacement = object()
    coordinator.gateway = replacement
    assert coordinator.early.gateway is replacement
