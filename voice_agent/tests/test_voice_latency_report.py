import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/voice_latency_report.py"
spec = importlib.util.spec_from_file_location("voice_latency_report", SCRIPT)
reporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reporter)


def step(kind, at_ms, revision=1, **state):
    return {"kind": kind, "at_ms": at_ms, "state": {"turn_revision": revision, **state}}


def call(steps, identity="call"):
    return {"id": identity, "turns": [{"number": 1, "steps": steps}]}


def test_acknowledgment_prefix_and_final_metrics_are_distinct():
    detail = call(
        [
            step("PAUSE_CANDIDATE", 1000),
            step("VOICE_ACK_AUDIO_STARTED", 1100, playback_id="ack"),
            step("VOICE_PROGRESS_AUDIO_STARTED", 1200, progress_kind="started"),
            step(
                "VOICE_PROGRESS_AUDIO_STARTED",
                1300,
                progress_kind="answer_prefix",
                chunk_id="chunk",
                playback_id="prefix",
            ),
            step("TURN_COMMITTED", 1500),
            step("VOICE_REPLY_AUDIO_STARTED", 2000, playback_id="reply"),
            step(
                "VOICE_AUDIO_STREAM_DONE",
                2100,
                audio_kind="progress",
                playback_id="prefix",
            ),
            step(
                "VOICE_AUDIO_STREAM_DONE", 2400, audio_kind="reply", playback_id="reply"
            ),
            step(
                "VOICE_BROWSER_PLAYBACK_PROGRESS",
                2600,
                audio_kind="reply",
                playback_status="completed",
                playback_id="reply",
            ),
        ]
    )
    report = reporter.build_report([detail])
    metrics = report["observations"][0]["metrics"]
    assert {name: value["latency_ms"] for name, value in metrics.items()} == {
        "first_acknowledgment_pcm": 100,
        "first_useful_prefix_pcm": 300,
        "first_final_reply_pcm": 1000,
        "final_server_stream_done": 1400,
        "browser_final_completion_report": 1600,
    }
    assert metrics["first_useful_prefix_pcm"]["chunk_id"] == "chunk"
    assert metrics["final_server_stream_done"]["correlation"] == "same_playback_id"
    assert report["summary"]["first_final_reply_pcm"]["p50_ms"] is None


def test_corrections_do_not_mix_revisions_or_classify_clarification_as_final():
    detail = call(
        [
            step("PAUSE_CANDIDATE", 100, revision=1),
            step("VOICE_REPLY_AUDIO_STARTED", 150, revision=1),
            step(
                "VOICE_EARLY_SPEECH_DECISION",
                160,
                revision=1,
                decision="rejected",
                reason="unclear",
                chunk_id="old",
            ),
            step("PAUSE_CANDIDATE", 1000, revision=2),
            step("TURN_COMMITTED", 1100, revision=2),
            step("VOICE_REPLY_AUDIO_STARTED", 1400, revision=2),
            step("VOICE_FINAL_TIMEOUT", 1500, revision=2, reason="deadline"),
        ]
    )
    report = reporter.build_report([detail])
    old, new = report["observations"]
    assert old["metrics"]["first_final_reply_pcm"]["status"] == "not_committed"
    assert old["metrics"]["first_final_reply_pcm"]["latency_ms"] is None
    assert old["early_speech_decisions"][0]["chunk_id"] == "old"
    assert new["metrics"]["first_final_reply_pcm"]["latency_ms"] == 400
    assert new["failures"][0]["kind"] == "VOICE_FINAL_TIMEOUT"


def test_missing_and_invalid_timings_remain_visible():
    details = [
        call([], "empty-turn"),
        call([step("VOICE_ACK_AUDIO_STARTED", 100)], "no-pause"),
        call(
            [
                step("PAUSE_CANDIDATE", 100),
                step("VOICE_ACK_AUDIO_STARTED", float("nan")),
            ],
            "invalid-time",
        ),
        call(
            [step("PAUSE_CANDIDATE", 100), step("VOICE_ACK_AUDIO_STARTED", 50)],
            "precedes",
        ),
        {"id": "no-turns", "turns": []},
    ]
    report = reporter.build_report(details)
    rows = report["observations"]
    assert len(rows) == 4
    assert [row["metrics"]["first_acknowledgment_pcm"]["status"] for row in rows] == [
        "missing_event",
        "missing_observed_pause",
        "invalid_event_time",
        "event_precedes_observed_pause",
    ]
    assert report["empty_calls"] == [
        {"call_id": "no-turns", "reason": "no saved speech attempts"}
    ]
    assert report["summary"]["first_acknowledgment_pcm"]["missing_count"] == 4


def test_unknown_revision_and_missing_playback_identity_are_explicit():
    detail = call(
        [
            {"kind": "PAUSE_CANDIDATE", "at_ms": 0},
            {"kind": "TURN_COMMITTED", "at_ms": 10},
            {"kind": "VOICE_REPLY_AUDIO_STARTED", "at_ms": 20},
            {
                "kind": "VOICE_AUDIO_STREAM_DONE",
                "at_ms": 40,
                "state": {"audio_kind": "reply"},
            },
        ]
    )
    row = reporter.build_report([detail])["observations"][0]
    assert row["turn_revision"] is None and not row["revision_known"]
    assert row["metrics"]["first_final_reply_pcm"]["status"] == "unknown_revision"
    assert row["metrics"]["first_final_reply_pcm"]["latency_ms"] is None
    assert (
        row["metrics"]["final_server_stream_done"]["correlation"]
        == "same_turn_revision_without_playback_id"
    )


def test_completion_for_another_playback_or_interruption_is_not_final_completion():
    row = reporter.build_report(
        [
            call(
                [
                    step("PAUSE_CANDIDATE", 100),
                    step("TURN_COMMITTED", 110),
                    step("VOICE_REPLY_AUDIO_STARTED", 150, playback_id="final"),
                    step(
                        "VOICE_AUDIO_STREAM_DONE",
                        200,
                        audio_kind="reply",
                        playback_id="other",
                    ),
                    step(
                        "VOICE_BROWSER_PLAYBACK_PROGRESS",
                        250,
                        audio_kind="reply",
                        playback_id="final",
                        playback_status="interrupted",
                    ),
                ]
            )
        ]
    )["observations"][0]
    assert row["metrics"]["final_server_stream_done"]["status"] == "missing_event"
    assert (
        row["metrics"]["browser_final_completion_report"]["status"] == "missing_event"
    )


def test_quantiles_require_twenty_actual_available_observations():
    details = [
        call(
            [
                step("PAUSE_CANDIDATE", 100),
                step("VOICE_ACK_AUDIO_STARTED", 100 + value),
            ],
            str(value),
        )
        for value in range(1, 21)
    ]
    insufficient = reporter.build_report(details[:19])["summary"][
        "first_acknowledgment_pcm"
    ]
    enough = reporter.build_report(details)["summary"]["first_acknowledgment_pcm"]
    assert insufficient["available_count"] == 19 and insufficient["p95_ms"] is None
    assert insufficient["sample_status"] == "insufficient_samples"
    assert enough["p50_ms"] == 10.5 and enough["p95_ms"] == 19.05
    assert enough["sample_status"] == "supplied_sample_quantiles"


@pytest.mark.parametrize(
    "value", [{"calls": [{"id": "summary"}]}, {"first_reply_pcm_s": 2}, "invalid"]
)
def test_reject_summaries_and_replay_rows_that_lack_original_steps(value):
    with pytest.raises(ValueError, match="saved call details"):
        reporter.as_calls(value)


def test_cli_writes_a_report_without_changing_its_input(tmp_path):
    input_path = tmp_path / "call.json"
    output_path = tmp_path / "report.json"
    raw = json.dumps(
        call([step("PAUSE_CANDIDATE", 100), step("VOICE_ACK_AUDIO_STARTED", 200)])
    )
    input_path.write_text(raw)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(input_path), "--output", str(output_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0 and not result.stdout and not result.stderr
    assert input_path.read_text() == raw
    report = json.loads(output_path.read_text())
    assert report["summary"]["first_acknowledgment_pcm"]["available_count"] == 1
    assert report["summary"]["first_acknowledgment_pcm"]["p95_ms"] is None
