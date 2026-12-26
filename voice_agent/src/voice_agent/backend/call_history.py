"""Private input-only recordings and a turn-oriented projection of real trace events."""

import io
import json
import re
import wave
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from voice_agent.storage import now, uid

router = APIRouter(prefix="/api/v1/calls", tags=["call history"])
MAX_CALL_PCM_BYTES = 20 * 60 * 32000
MAX_LISTENER_PCM_BYTES = 64 * 1024 * 1024
SUMMARY = """SELECT session_id AS id, started_at, ended_at, status, duration_ms,
                     COALESCE(length(pcm)>0, 0) AS has_audio FROM call_records"""
STEP_LABELS = {
    "SPEECH_STARTED": "Speech started",
    "SPEECH_RESUMED": "Speech resumed",
    "PAUSE_CANDIDATE": "Pause",
    "TURN_CHECK_REQUESTED": "Pause wait before acoustic turn check",
    "TURN_MODEL_RESULT": "Turn detector result",
    "TURN_CHECK_UNAVAILABLE": "Turn detector unavailable; waiting",
    "TURN_INCOMPLETE": "Turn still open",
    "END_OF_TURN_DETECTED": "Acoustic end detected",
    "SILENCE_CONFIRMATION_REQUESTED": "Wait before long-pause interpretation",
    "SILENCE_CONFIRMATION_HELD": "Held after a longer pause",
    "SEMANTIC_UNDERSTANDING_HELD": "Waiting for a complete thought",
    "RESUMED_SPEECH_CONFIRMATION_REQUESTED": "Checking resumed speech",
    "VOICE_SNAPSHOT_STARTED": "Partial listener received audio",
    "VOICE_SNAPSHOT_CANCELLED": "Partial listener superseded or stopped",
    "VOICE_DRAFT_PROPOSAL": "Gemma proposed a draft",
    "VOICE_RESPONSE_CONTEXT": "Response context prepared for this chunk",
    "VOICE_EARLY_SPEECH_PROPOSED": "Response model proposed early speech",
    "VOICE_EARLY_SPEECH_DECISION": "Early speech validation decision",
    "VOICE_EARLY_SPEECH_SELECTED": "Early speech selected for playback",
    "VOICE_EARLY_SPEECH_DISCARDED": "Early speech discarded",
    "VOICE_REPLY_CONTINUATION": "Spoken answer continues the confirmed opening",
    "SELECT_CAPABILITY_COMPLETED": "Reply route selected",
    "PROVISIONAL_UNDERSTANDING_FAILED": "Snapshot could not be interpreted",
    "VOICE_HANDOFF_STARTED": "Preliminary lookup started",
    "VOICE_HANDOFF_READY": "Preliminary lookup ready",
    "VOICE_HANDOFF_SUPERSEDED": "Preliminary lookup replaced",
    "VOICE_HANDOFF_FAILED": "Preliminary lookup failed",
    "INFER_COMPLETED": "Final understanding returned",
    "INFER_FAILED": "Final understanding failed",
    "TURN_COMMITTED": "Turn committed",
    "VOICE_CLARIFICATION_NEEDED": "Clarification requested",
    "VOICE_FINAL_TIMEOUT": "Final understanding timed out",
    "VOICE_PROCESSING_FAILED": "Voice processing failed",
    "TURN_ABORTED": "Turn aborted",
    "DISPATCH_HANDLER_COMPLETED": "Task lookup dispatched",
    "BUILD_RESPONSE_STATE_COMPLETED": "Text response generated",
    "VALIDATE_RESULT_COMPLETED": "Task result checked",
    "PUBLISH_RESPONSE_STATE_COMPLETED": "Reply published",
    "VOICE_REPLY_TEXT_AVAILABLE": "Commit to text observed by speaker (total)",
    "VOICE_TTS_REQUESTED": "Speech synthesis requested",
    "VOICE_BROWSER_AUDIO_SCHEDULED": "Browser scheduled audio",
    "VOICE_BROWSER_PLAYBACK_PROGRESS": "Browser playback completed or interrupted",
    "VOICE_PROGRESS_QUEUED": "Progress update queued",
    "VOICE_PROGRESS_AUDIO_STARTED": "Progress audio started",
    "VOICE_ACK_AUDIO_STARTED": "Pause acknowledgment audio started",
    "VOICE_REPLY_AUDIO_STARTED": "First reply audio from synthesis",
    "VOICE_AUDIO_STREAM_DONE": "Speech model finished streaming",
    "VOICE_REPLY_AUDIO_UNAVAILABLE": "Speech unavailable; text kept",
    "CALL_RECORDING_LIMIT": "Call reached the recording limit",
}
END_STATES = {
    "TURN_COMMITTED": "committed",
    "VOICE_CLARIFICATION_NEEDED": "clarification",
    "SEMANTIC_UNDERSTANDING_HELD": "held",
    "SILENCE_CONFIRMATION_HELD": "held",
    "INFER_FAILED": "failed",
    "VOICE_FINAL_TIMEOUT": "failed",
    "VOICE_PROCESSING_FAILED": "failed",
    "TURN_ABORTED": "aborted",
}


def initialize_calls(store):
    with store.lock, store.db:
        store.db.execute("""
            CREATE TABLE IF NOT EXISTS call_records(
                session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
                started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
                duration_ms INTEGER NOT NULL DEFAULT 0, pcm BLOB
            )
        """)
        store.db.execute("""
            CREATE TABLE IF NOT EXISTS call_listener_clips(
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES call_records(session_id) ON DELETE CASCADE,
                pcm BLOB NOT NULL
            )
        """)
        store.db.execute(
            "CREATE INDEX IF NOT EXISTS call_listener_session_idx ON call_listener_clips(session_id)"
        )
        store.db.execute("""UPDATE sessions SET status='closed' WHERE id IN
            (SELECT session_id FROM call_records WHERE status='active')""")
        store.db.execute(
            "UPDATE call_records SET status='interrupted', ended_at=? WHERE status='active'",
            (now(),),
        )


def start_recording(store, session_id):
    store.write(
        "INSERT INTO call_records(session_id, started_at, status) VALUES(?,?,'active')",
        (session_id, now()),
    )


def listener_recorder(store, session_id):
    size = 0

    def save(pcm):
        nonlocal size
        if not pcm or size + len(pcm) > MAX_LISTENER_PCM_BYTES:
            return None
        clip_id = uid()
        store.write(
            "INSERT INTO call_listener_clips VALUES(?,?,?)", (clip_id, session_id, pcm)
        )
        size += len(pcm)
        return clip_id

    return save


def finish_recording(
    store,
    session_id: str,
    pcm: bytes | bytearray | None,
    status: str,
    *,
    duration_ms: int | None = None,
):
    """Close a call, retaining PCM only when the caller explicitly supplied it."""
    duration = duration_ms if duration_ms is not None else len(pcm or b"") // 32
    if duration < 0:
        raise ValueError("Call duration cannot be negative.")
    retained = bytes(pcm) if pcm is not None else None
    with store.lock, store.db:
        store.db.execute(
            """UPDATE call_records SET ended_at=?,status=?,duration_ms=?,pcm=?
               WHERE session_id=? AND status='active'""",
            (now(), status, duration, retained, session_id),
        )
        store.db.execute(
            "UPDATE sessions SET status='closed' WHERE id=?", (session_id,)
        )


def summary(row):
    return {**row, "has_audio": bool(row["has_audio"])}


def turn_projection(store, call):
    sid = call["id"]
    rows = store.rows(
        """SELECT e.payload,t.input_json FROM traces t JOIN events e ON e.trace_id=t.id
           WHERE t.session_id=? ORDER BY e.seq""",
        (sid,),
    )
    replies = {}
    for row in store.rows(
        "SELECT payload FROM response_records WHERE session_id=? ORDER BY rowid", (sid,)
    ):
        value = json.loads(row["payload"])
        if value.get("delivery_status") in {
            "PUBLISHED_UI",
            "ACKNOWLEDGED_UI",
            "PARTIALLY_PUBLISHED",
        } and value.get("text_content"):
            replies[value.get("turn_id")] = value

    groups = {}
    acoustic_checks = {}
    last_gap_marker = {}
    measured_spans = {
        "VOICE_DRAFT_PROPOSAL",
        "VOICE_RESPONSE_CONTEXT",
        "VOICE_EARLY_SPEECH_PROPOSED",
        "VOICE_EARLY_SPEECH_DECISION",
        "VOICE_EARLY_SPEECH_SELECTED",
        "VOICE_EARLY_SPEECH_DISCARDED",
        "INFER_COMPLETED",
        "INFER_FAILED",
        "TURN_COMMITTED",
        "SELECT_CAPABILITY_COMPLETED",
        "DISPATCH_HANDLER_COMPLETED",
        "VALIDATE_RESULT_COMPLETED",
        "BUILD_RESPONSE_STATE_COMPLETED",
        "PUBLISH_RESPONSE_STATE_COMPLETED",
        "VOICE_REPLY_TEXT_AVAILABLE",
        "VOICE_REPLY_AUDIO_STARTED",
        "VOICE_ACK_AUDIO_STARTED",
        "VOICE_PROGRESS_AUDIO_STARTED",
        "VOICE_AUDIO_STREAM_DONE",
    }
    started = datetime.fromisoformat(call["started_at"])
    for row in rows:
        event = json.loads(row["payload"])
        kind = event.get("event_type")
        if kind not in STEP_LABELS:
            continue
        state = event.get("state_after", {})
        draft = state.get("draft") or {}
        key = (
            state.get("call_draft_id")
            or draft.get("draft_id")
            or state.get("draft_id")
            or json.loads(row["input_json"]).get("call_draft_id")
        )
        if not key:
            continue
        turn = groups.setdefault(
            key,
            {
                "number": len(groups) + 1,
                "status": "listening",
                "objectives": [],
                "reply": None,
                "steps": [],
                "final_state": None,
                "reply_source": None,
            },
        )
        elapsed = max(
            0,
            round(
                (
                    datetime.fromisoformat(event["wall_clock_timestamp"]) - started
                ).total_seconds()
                * 1000
            ),
        )
        duration = None
        trace_revision = (event.get("trace_id"), event.get("turn_revision"))
        event_finish = event.get("monotonic_end")
        if kind == "PAUSE_CANDIDATE":
            last_gap_marker[trace_revision] = event_finish
        elif kind in {"TURN_CHECK_REQUESTED", "SILENCE_CONFIRMATION_REQUESTED"}:
            if kind == "TURN_CHECK_REQUESTED":
                acoustic_checks[trace_revision] = event_finish
            start = last_gap_marker.get(trace_revision)
            if isinstance(start, (int, float)) and isinstance(
                event_finish, (int, float)
            ):
                duration = max(0, round((event_finish - start) * 1000))
        elif kind in {"TURN_MODEL_RESULT", "TURN_CHECK_UNAVAILABLE"}:
            last_gap_marker[trace_revision] = event_finish
            start = acoustic_checks.get(trace_revision)
            observed = state.get("stage_duration_ms")
            if isinstance(observed, (int, float)):
                duration = max(0, round(observed))
            elif isinstance(start, (int, float)) and isinstance(
                event_finish, (int, float)
            ):
                duration = max(0, round((event_finish - start) * 1000))
        elif kind in measured_spans:
            start, finish = event.get("monotonic_start"), event.get("monotonic_end")
            if isinstance(start, (int, float)) and isinstance(finish, (int, float)):
                duration = max(0, round((finish - start) * 1000))
            if isinstance(state.get("stage_duration_ms"), (int, float)):
                duration = max(0, round(state["stage_duration_ms"]))
        result = state.get("result") or {}
        result = result if isinstance(result, dict) else {}
        step_state = {
            name: state[name]
            for name in (
                "reason",
                "message",
                "prediction",
                "audio_boundary_ms",
                "audio_start_ms",
                "audio_end_ms",
                "input_audio_seconds",
                "capability_id",
                "handoff_id",
                "status",
                "text",
                "turn_revision",
                "call_audio_ms",
                "capture_continues",
                "synthesis_model",
                "audio_kind",
                "progress_kind",
                "schedule_delay_ms",
                "playback_status",
                "played_ms",
                "queued_ms",
                "fully_rendered_text",
                "partial_phrase",
                "report_roundtrip_ms",
                "route_wait_ms",
                "tts_slot_wait_ms",
                "failure_kind",
                "reply_model_ms",
                "snapshot_input_start_ms",
                "snapshot_input_end_ms",
                "snapshot_input_mode",
                "previous_processed_ms",
                "chunk_id",
                "draft_id",
                "speech_candidate",
                "context_snapshot",
                "model_input",
                "model_messages",
                "playback_id",
                "response_id",
                "decision",
                "basis",
                "model",
                "prompt",
                "confirmed_prefix",
                "omitted_prefix",
            )
            if name in state
        }
        if kind == "INFER_COMPLETED":
            step_state["model_output"] = result.get("raw_output")
            step_state["gateway_model_ms"] = result.get("latency_ms")
        elif kind == "INFER_FAILED":
            step_state["error"] = event.get("error_metadata")
        elif kind == "BUILD_RESPONSE_STATE_COMPLETED":
            response = state.get("response") or {}
            metadata = response.get("generation_metadata") or {}
            step_state["gateway_model_ms"] = metadata.get("latency_ms")
        elif kind == "SELECT_CAPABILITY_COMPLETED":
            step_state["routes"] = [
                {
                    k: x[k]
                    for k in ("text", "route", "capability_id", "reason")
                    if k in x
                }
                for x in state.get("decisions", [])
            ]
        elif kind == "DISPATCH_HANDLER_COMPLETED":
            step_state["tasks"] = [
                {k: x[k] for k in ("task_id", "voice_handoff_id", "error") if k in x}
                for x in state.get("handler_outcomes", [])
            ]
        elif (
            kind == "VOICE_DRAFT_PROPOSAL"
            and draft.get("audio_boundary_ms") is not None
        ):
            step_state["audio_boundary_ms"] = draft["audio_boundary_ms"]
        clip_id = state.get("listener_clip_id")
        if kind in {"INFER_COMPLETED", "INFER_FAILED"}:
            clip_id = json.loads(row["input_json"]).get("listener_clip_id")
            if prompt_id := (result.get("prompt") or {}).get("prompt_id"):
                step_state["prompt_id"] = prompt_id
        turn["steps"].append(
            {
                "kind": kind,
                "module_id": event.get("module_id"),
                "label": STEP_LABELS[kind],
                "clip_url": f"/api/v1/calls/{sid}/clips/{clip_id}/audio"
                if clip_id
                else None,
                "at_ms": elapsed,
                "duration_ms": duration,
                "timing_start_ms": max(0, elapsed - duration)
                if duration is not None
                else None,
                "proposal": state.get("proposal"),
                "draft": draft or None,
                "decision": state.get("decision"),
                "state": step_state,
            }
        )
        if kind in END_STATES and turn["status"] != "committed":
            turn["status"] = END_STATES[kind]
        if kind == "TURN_COMMITTED":
            semantic = state.get("semantic") or {}
            turn["objectives"] = semantic.get("objectives") or []
            turn["final_state"] = semantic
            if response := replies.get(event.get("turn_id")):
                turn["reply"] = response["text_content"]
                metadata = response.get("generation_metadata") or {}
                profile = {
                    "GENERAL_CONVERSATION": "general_conversation",
                    "GROUNDED_ANSWER": "grounded_response",
                    "CLARIFICATION": "clarification",
                    "ERROR": "unsupported_request",
                    "KNOWLEDGE_UNAVAILABLE": "unsupported_request",
                    "UNSUPPORTED_REQUEST": "unsupported_request",
                }.get(response.get("response_type"))
                version = response.get("prompt_version")
                turn["reply_source"] = {
                    "type": response.get("response_type"),
                    "model": metadata.get("model_identifier"),
                    "prompt": f"{profile} v{version}"
                    if profile and version
                    else profile,
                    "task_count": len(response.get("source_task_ids") or []),
                }
        elif kind == "VOICE_CLARIFICATION_NEEDED" and turn["status"] != "committed":
            turn["reply"] = state.get("text")
    for turn in groups.values():
        if call["status"] != "active" and turn["status"] == "listening":
            turn["status"] = "not_committed"
    return list(groups.values())


@router.get("")
async def list_calls(request: Request):
    db = request.app.state.store
    return {
        "calls": [
            summary(row) for row in db.rows(SUMMARY + " ORDER BY started_at DESC")
        ]
    }


@router.get("/{call_id}")
async def call_details(call_id: str, request: Request):
    db = request.app.state.store
    rows = db.rows(SUMMARY + " WHERE session_id=?", (call_id,))
    if not rows:
        raise HTTPException(404, "Saved call not found.")
    result = summary(rows[0])
    return {**result, "turns": turn_projection(db, result)}


@router.get("/{call_id}/audio", response_class=Response)
async def call_audio(
    call_id: str,
    request: Request,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
):
    rows = request.app.state.store.rows(
        "SELECT pcm FROM call_records WHERE session_id=? AND length(pcm)>0", (call_id,)
    )
    if not rows:
        raise HTTPException(404, "No input recording for this call.")
    return wav_response(rows[0]["pcm"], range_header)


@router.get("/{call_id}/clips/{clip_id}/audio", response_class=Response)
async def listener_audio(
    call_id: str,
    clip_id: str,
    request: Request,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
):
    rows = request.app.state.store.rows(
        "SELECT pcm FROM call_listener_clips WHERE session_id=? AND id=?",
        (call_id, clip_id),
    )
    if not rows:
        raise HTTPException(404, "No retained audio for this listener invocation.")
    return wav_response(rows[0]["pcm"], range_header)


def wav_response(pcm, range_header):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    audio = out.getvalue()
    headers = {
        "Cache-Control": "private, no-store",
        "Accept-Ranges": "bytes",
        "X-Content-Type-Options": "nosniff",
    }
    if range_header:
        match = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", range_header)
        if match and any(match.groups()):
            left, right = match.groups()
            start = int(left) if left else max(0, len(audio) - int(right))
            end = min(int(right), len(audio) - 1) if left and right else len(audio) - 1
            if 0 <= start <= end:
                headers["Content-Range"] = f"bytes {start}-{end}/{len(audio)}"
                return Response(
                    audio[start : end + 1],
                    status_code=206,
                    media_type="audio/wav",
                    headers=headers,
                )
        headers["Content-Range"] = f"bytes */{len(audio)}"
        return Response(status_code=416, headers=headers)
    return Response(audio, media_type="audio/wav", headers=headers)


class CallDeletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] | None = Field(default=None, min_length=1, max_length=500)
    all: bool = False
    from_: AwareDatetime | None = Field(default=None, alias="from")
    to: AwareDatetime | None = None


@router.post("/delete")
async def delete_calls(selection: CallDeletion, request: Request):
    from voice_agent.backend.call_purge import purge_calls

    date_range = selection.from_ is not None or selection.to is not None
    if sum((selection.all, selection.ids is not None, date_range)) != 1:
        raise HTTPException(422, "Select calls, one date range, or all calls.")
    if date_range and (
        selection.from_ is None
        or selection.to is None
        or selection.from_ >= selection.to
    ):
        raise HTTPException(422, "A date range needs an earlier start and a later end.")
    db = request.app.state.store
    if selection.ids is not None:
        ids = list(dict.fromkeys(selection.ids))
    else:
        query = "SELECT session_id FROM call_records"
        args = ()
        if date_range:
            query += " WHERE started_at>=? AND started_at<?"
            args = tuple(
                value.astimezone(UTC).isoformat()
                for value in (selection.from_, selection.to)
            )
        ids = [row["session_id"] for row in db.rows(query, args)]
    if not ids:
        return {"deleted": 0, "trace_ids": []}
    markers = ",".join("?" for _ in ids)
    trace_ids = [
        row["id"]
        for row in db.rows(
            f"SELECT id FROM traces WHERE session_id IN ({markers})", ids
        )
    ]
    return {"deleted": await purge_calls(request.app, ids), "trace_ids": trace_ids}
