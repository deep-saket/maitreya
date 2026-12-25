import json

from voice_agent.backend.call_history import turn_projection
from voice_agent.storage import Store, now, uid


def test_chunk_response_context_and_decisions_remain_inspectable_without_audio():
    store = Store(":memory:")
    try:
        session = store.session()["id"]
        trace = uid()
        timestamp = now()
        store.write(
            "INSERT INTO traces VALUES(?,?,?,?,?,?,?)",
            (trace, session, uid(), "{}", "{}", timestamp, "completed"),
        )
        store.write("CREATE TABLE response_records(session_id TEXT,payload TEXT)")
        candidate = {
            "kind": "answer_prefix",
            "text": "LoRA stands for Low-Rank Adaptation.",
            "basis": "model_knowledge",
            "source_task_ids": [],
        }
        kinds = [
            "VOICE_RESPONSE_CONTEXT",
            "VOICE_EARLY_SPEECH_PROPOSED",
            "VOICE_EARLY_SPEECH_DECISION",
            "VOICE_EARLY_SPEECH_SELECTED",
            "VOICE_EARLY_SPEECH_DISCARDED",
        ]
        for kind in kinds:
            store.event(
                {
                    "event_id": uid(),
                    "trace_id": trace,
                    "event_type": kind,
                    "module_id": "module-3",
                    "wall_clock_timestamp": timestamp,
                    "monotonic_start": 1.0,
                    "monotonic_end": 1.2,
                    "state_after": {
                        "draft_id": "draft",
                        "chunk_id": "draft:1:2000",
                        "audio_boundary_ms": 2000,
                        "speech_candidate": candidate,
                        "decision": "accepted",
                        "reason": "current general-conversation request",
                        "context_snapshot": {
                            "current_tasks": [],
                            "objective": "Explain LoRA",
                            "pcm": "must not be retained",
                            "api_key": "fixture-credential",
                        },
                        "model": {"deployment_id": "fixture-deployment"},
                        "prompt": {"prompt_id": "early_voice_response", "version": 1},
                    },
                }
            )
        turns = turn_projection(
            store, {"id": session, "started_at": timestamp, "status": "completed"}
        )
        assert len(turns) == 1
        steps = turns[0]["steps"]
        assert [step["kind"] for step in steps] == kinds
        assert all(step["module_id"] == "module-3" for step in steps)
        assert all(step["duration_ms"] == 200 for step in steps)
        assert all(step["clip_url"] is None for step in steps)
        context = steps[0]["state"]["context_snapshot"]
        assert context["current_tasks"] == []
        assert "pcm" not in context
        assert context["api_key"] == "[REDACTED]"
        assert steps[1]["state"]["speech_candidate"] == candidate
        assert steps[2]["state"]["reason"] == "current general-conversation request"
        assert steps[2]["decision"] == "accepted"
        assert steps[3]["state"]["chunk_id"] == "draft:1:2000"
        assert "must not be retained" not in json.dumps(turns)
    finally:
        store.db.close()
