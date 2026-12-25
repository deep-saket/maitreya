"""Report saved voice timing without inference, audio access or invented samples."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

MINIMUM_SAMPLES = 20
METRICS = (
    "first_acknowledgment_pcm",
    "first_useful_prefix_pcm",
    "first_final_reply_pcm",
    "final_server_stream_done",
    "browser_final_completion_report",
)
FAILURE_EVENTS = frozenset(
    {
        "VOICE_REPLY_AUDIO_UNAVAILABLE",
        "VOICE_PROCESSING_FAILED",
        "PROVISIONAL_UNDERSTANDING_FAILED",
        "VOICE_FINAL_TIMEOUT",
        "TURN_ABORTED",
        "TURN_CHECK_UNAVAILABLE",
        "INFER_FAILED",
    }
)


def finite_time(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            return None
        if math.isfinite(number) and number >= 0:
            return number
    return None


def step_state(step: dict) -> dict:
    state = step.get("state")
    return state if isinstance(state, dict) else {}


def revision(step: dict) -> int | None:
    value = step_state(step).get("turn_revision", step.get("turn_revision"))
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0
        else None
    )


def first_event(steps: list[dict], predicate) -> dict | None:
    matching = [step for step in steps if predicate(step)]
    if not matching:
        return None
    if finite_time(matching[0].get("at_ms")) is None:
        return matching[0]
    timed = [step for step in matching if finite_time(step.get("at_ms")) is not None]
    return min(timed, key=lambda step: step["at_ms"]) if timed else matching[0]


def observed_metric(
    event: dict | None,
    baseline: float | None,
    *,
    committed: bool = True,
    correlation: str = "same_turn_revision",
) -> dict:
    state = step_state(event) if event else {}
    at_ms = finite_time(event.get("at_ms")) if event else None
    if not committed:
        status = "not_committed"
    elif event is None:
        status = "missing_event"
    elif baseline is None:
        status = "missing_observed_pause"
    elif at_ms is None:
        status = "invalid_event_time"
    elif at_ms < baseline:
        status = "event_precedes_observed_pause"
    else:
        status = "available"
    return {
        "status": status,
        "latency_ms": round(at_ms - baseline, 3) if status == "available" else None,
        "event_kind": event.get("kind") if event else None,
        "event_at_ms": at_ms,
        "chunk_id": state.get("chunk_id"),
        "playback_id": state.get("playback_id"),
        "correlation": correlation,
    }


def matching_final(event: dict, final: dict | None, kind: str) -> bool:
    state = step_state(event)
    if event.get("kind") != kind or state.get("audio_kind") != "reply":
        return False
    if (
        kind == "VOICE_BROWSER_PLAYBACK_PROGRESS"
        and state.get("playback_status") != "completed"
    ):
        return False
    final_id = step_state(final).get("playback_id") if final else None
    return not final_id or state.get("playback_id") == final_id


def observation(
    call_id: str, turn: dict, index: int, rev: int | None, steps: list[dict]
) -> dict:
    pause = first_event(steps, lambda step: step.get("kind") == "PAUSE_CANDIDATE")
    baseline = finite_time(pause.get("at_ms")) if pause else None
    committed = any(step.get("kind") == "TURN_COMMITTED" for step in steps)
    ack = first_event(steps, lambda step: step.get("kind") == "VOICE_ACK_AUDIO_STARTED")
    prefix = first_event(
        steps,
        lambda step: (
            step.get("kind") == "VOICE_PROGRESS_AUDIO_STARTED"
            and (
                step_state(step).get("progress_kind") == "answer_prefix"
                or step_state(step).get("audio_kind") == "answer_prefix"
            )
        ),
    )
    final = first_event(
        steps, lambda step: step.get("kind") == "VOICE_REPLY_AUDIO_STARTED"
    )
    final_id = step_state(final).get("playback_id") if final else None
    stream_done = first_event(
        steps, lambda step: matching_final(step, final, "VOICE_AUDIO_STREAM_DONE")
    )
    browser_done = first_event(
        steps,
        lambda step: matching_final(step, final, "VOICE_BROWSER_PLAYBACK_PROGRESS"),
    )
    correlation = (
        "same_playback_id" if final_id else "same_turn_revision_without_playback_id"
    )
    metrics = {
        "first_acknowledgment_pcm": observed_metric(ack, baseline),
        "first_useful_prefix_pcm": observed_metric(prefix, baseline),
        "first_final_reply_pcm": observed_metric(final, baseline, committed=committed),
        "final_server_stream_done": observed_metric(
            stream_done, baseline, committed=committed, correlation=correlation
        ),
        "browser_final_completion_report": observed_metric(
            browser_done, baseline, committed=committed, correlation=correlation
        ),
    }
    if rev is None:
        for metric in metrics.values():
            if metric["status"] == "available":
                metric.update(status="unknown_revision", latency_ms=None)
    decisions, failures = [], []
    for step in steps:
        state = step_state(step)
        if step.get("kind") in FAILURE_EVENTS:
            failures.append(
                {
                    "kind": step["kind"],
                    "at_ms": finite_time(step.get("at_ms")),
                    **{
                        name: state[name]
                        for name in ("reason", "failure_kind")
                        if name in state
                    },
                }
            )
        if step.get("kind") in {
            "VOICE_EARLY_SPEECH_DECISION",
            "VOICE_EARLY_SPEECH_DISCARDED",
        }:
            decisions.append(
                {
                    "kind": step["kind"],
                    "at_ms": finite_time(step.get("at_ms")),
                    **{
                        name: state[name]
                        for name in ("decision", "reason", "chunk_id")
                        if name in state
                    },
                }
            )
    return {
        "call_id": call_id,
        "turn_number": turn.get("number"),
        "turn_index": index,
        "turn_revision": rev,
        "revision_known": rev is not None,
        "committed": committed,
        "baseline_event": "PAUSE_CANDIDATE",
        "baseline_at_ms": baseline,
        "metrics": metrics,
        "failures": failures,
        "early_speech_decisions": decisions,
    }


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower, upper = math.floor(position), math.ceil(position)
    return round(
        ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 3
    )


def as_calls(value: Any) -> list[dict]:
    if isinstance(value, dict) and "calls" in value:
        value = value["calls"]
    values = value if isinstance(value, list) else [value]
    if any(
        not isinstance(call, dict) or not isinstance(call.get("turns"), list)
        for call in values
    ):
        raise ValueError(
            "Use saved call details with turns/steps, not call-list summaries or latency replay rows."
        )
    return values


def build_report(calls: list[dict]) -> dict:
    observations = []
    empty_calls = []
    for call_index, call in enumerate(calls, 1):
        call_id = str(call.get("id") or f"input-call-{call_index}")
        if not call["turns"]:
            empty_calls.append(
                {"call_id": call_id, "reason": "no saved speech attempts"}
            )
        for index, turn in enumerate(call["turns"], 1):
            if not isinstance(turn, dict) or not isinstance(turn.get("steps"), list):
                raise TypeError("Every saved turn must contain a steps array.")
            groups = defaultdict(list)
            for step in turn["steps"]:
                if not isinstance(step, dict):
                    raise TypeError("Saved steps must be JSON objects.")
                groups[revision(step)].append(step)
            if not groups:
                groups[None] = []
            observations.extend(
                observation(call_id, turn, index, rev, steps)
                for rev, steps in groups.items()
            )
    summary = {}
    for metric in METRICS:
        values = [
            item["metrics"][metric]["latency_ms"]
            for item in observations
            if item["metrics"][metric]["status"] == "available"
        ]
        enough = len(values) >= MINIMUM_SAMPLES
        missing_by_status = defaultdict(int)
        for item in observations:
            status = item["metrics"][metric]["status"]
            if status != "available":
                missing_by_status[status] += 1
        summary[metric] = {
            "available_count": len(values),
            "missing_count": len(observations) - len(values),
            "missing_by_status": dict(missing_by_status),
            "sample_status": "supplied_sample_quantiles"
            if enough
            else "insufficient_samples",
            "p50_ms": percentile(values, 0.5) if enough else None,
            "p95_ms": percentile(values, 0.95) if enough else None,
        }
    return {
        "schema_version": 1,
        "timing_source": "saved_call_steps.at_ms",
        "baseline": "first observed PAUSE_CANDIDATE within the same call, turn and revision",
        "minimum_quantile_samples": MINIMUM_SAMPLES,
        "call_count": len(calls),
        "observation_count": len(observations),
        "empty_calls": empty_calls,
        "limitations": [
            "Observed pause is a controller event, not measured acoustic speech end.",
            "PCM started means server output; server stream completion is not device playback completion.",
            "Browser completion is a receipt observed by the server, not proof of physical audibility.",
            "Missing revision or playback IDs are retained and their weaker correlation is explicit.",
            "Quantiles describe only supplied observations; twenty samples do not establish representative latency or causal improvement.",
            "Use matched deployment/configuration/input conditions before comparing reports. No audio or model inference is read or run.",
        ],
        "observations": observations,
        "summary": summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs", nargs="+", help="Saved call-detail JSON file(s), or - for stdin"
    )
    parser.add_argument("--output", type=Path, help="Write JSON here instead of stdout")
    arguments = parser.parse_args()
    calls = []
    try:
        for name in arguments.inputs:
            source = sys.stdin.read() if name == "-" else Path(name).read_text()
            calls.extend(as_calls(json.loads(source)))
        output = json.dumps(build_report(calls), indent=2, allow_nan=False) + "\n"
    except (OSError, ValueError, TypeError) as error:
        parser.exit(2, f"Invalid saved-call input: {error}\n")
    if arguments.output:
        arguments.output.write_text(output)
    else:
        sys.stdout.write(output)


if __name__ == "__main__":
    main()
