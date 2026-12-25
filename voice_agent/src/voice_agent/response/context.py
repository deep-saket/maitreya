"""Replaceable bounded session context. Publication is distinct from receipt."""

import json
import math


def early_speech_context(repository, session_id, draft_id, revision):
    """Project current-draft proposals separately from browser playback receipts.

    The browser's complete rendered phrases are the only source for continuation.
    A generated proposal or a first-frame scheduling event proves no playback.
    """
    result = {
        "generated_prefixes": [],
        "playback_receipts": [],
        "confirmed_prefix": "",
    }
    if not draft_id or revision is None:
        return result
    rows = repository.db.execute(
        """SELECT e.payload FROM events e JOIN traces t ON e.trace_id=t.id
           WHERE t.session_id=?
           AND COALESCE(json_extract(e.payload,'$.state_after.call_draft_id'),
                        json_extract(e.payload,'$.state_after.draft_turn_id'),
                        json_extract(e.payload,'$.state_after.draft_id'))=?
           AND COALESCE(json_extract(e.payload,'$.state_after.turn_revision'),
                        json_extract(e.payload,'$.turn_revision'))=?
           AND json_extract(e.payload,'$.event_type') IN
               ('VOICE_EARLY_SPEECH_PROPOSED','VOICE_BROWSER_PLAYBACK_PROGRESS')
           ORDER BY e.seq DESC LIMIT 32""",
        (session_id, draft_id, revision),
    ).fetchall()
    seen_playbacks = set()
    for (payload,) in rows:
        event = json.loads(payload)
        state = event.get("state_after", {})
        if event.get("event_type") == "VOICE_EARLY_SPEECH_PROPOSED":
            candidate = state.get("speech_candidate") or {}
            text = candidate.get("text")
            if candidate.get("kind") == "answer_prefix" and isinstance(text, str):
                result["generated_prefixes"].append(
                    {"chunk_id": state.get("chunk_id"), "text": text[:200]}
                )
            continue
        if (
            state.get("audio_kind") != "answer_prefix"
            and state.get("progress_kind") != "answer_prefix"
        ):
            continue
        playback_id = state.get("playback_id")
        if not playback_id or playback_id in seen_playbacks:
            continue
        seen_playbacks.add(playback_id)
        receipt = {
            name: state.get(name)
            for name in (
                "playback_id",
                "chunk_id",
                "playback_status",
                "played_ms",
                "queued_ms",
                "fully_rendered_text",
                "partial_phrase",
            )
        }
        result["playback_receipts"].append(receipt)
        rendered = receipt["fully_rendered_text"]
        played = receipt["played_ms"]
        if (
            not result["confirmed_prefix"]
            and receipt["playback_status"] in {"completed", "interrupted"}
            and isinstance(rendered, str)
            and 0 < len(rendered.strip()) <= 200
            and isinstance(played, (int, float))
            and not isinstance(played, bool)
            and math.isfinite(played)
            and played > 0
        ):
            # Multiple gaps can contain different candidates. Reuse the latest
            # confirmed phrase; never concatenate or infer missing word boundaries.
            result["confirmed_prefix"] = rendered.strip()
    return result


def confirmed_early_prefix(repository, session_id, draft_id, revision):
    return early_speech_context(repository, session_id, draft_id, revision)[
        "confirmed_prefix"
    ]


def spoken_continuation(full_text: str, confirmed_prefix: str) -> str:
    """Remove only a complete exact opening already confirmed rendered."""
    if not confirmed_prefix or not full_text.startswith(confirmed_prefix):
        return full_text
    remaining = full_text[len(confirmed_prefix) :]
    if remaining and not remaining[0].isspace():
        return full_text
    return remaining.lstrip()


class SessionContextProvider:
    def __init__(self, repository, history_limit=8, char_budget=10000):
        self.repository = repository
        self.history_limit = max(0, min(history_limit, 30))
        self.char_budget = max(512, min(char_budget, 32000))

    def snapshot(self, session_id, exclude_request_id=None):
        db = self.repository.db
        rows = db.execute(
            "SELECT payload FROM response_records WHERE session_id=? ORDER BY rowid DESC LIMIT ?",
            (session_id, self.history_limit * 2),
        ).fetchall()
        message_rows = db.execute(
            """SELECT json_extract(e.payload,'$.state_after') FROM traces t
               JOIN events e ON e.trace_id=t.id WHERE t.session_id=?
               AND json_extract(e.payload,'$.event_type')='VOICE_BROWSER_PLAYBACK_PROGRESS'
               ORDER BY e.seq DESC LIMIT 64""",
            (session_id,),
        ).fetchall()
        voice_progress = {}
        for (payload,) in message_rows:
            data = json.loads(payload)
            if rid := data.get("response_id"):
                voice_progress.setdefault(rid, data)
        messages, keys, tasks = [], [], []
        used, dropped = 0, 0
        for row in rows:
            response = json.loads(row[0])
            if (
                response["request_id"] == exclude_request_id
                or response["response_status"] != "COMPLETED"
                or response["delivery_status"]
                not in {"PUBLISHED_UI", "ACKNOWLEDGED_UI", "PARTIALLY_PUBLISHED"}
            ):
                continue
            request_row = db.execute(
                "SELECT payload FROM agent_requests WHERE request_id=?",
                (response["request_id"],),
            ).fetchone()
            request = json.loads(request_row[0]) if request_row else {}
            user = request.get("semantic", {}).get("objectives", [])
            user_text = (
                request.get("input_text", "").strip()
                or " ".join(item for item in user if isinstance(item, str)).strip()
            )
            if not user_text or not response["text_content"].strip():
                continue
            pair = [
                {"role": "user", "content": user_text},
                {
                    "role": "assistant",
                    "content": response["text_content"],
                    "delivery_status": response["delivery_status"],
                },
            ]
            if playback := voice_progress.get(response.get("response_id")):
                pair[1]["voice_playback"] = {
                    name: playback[name]
                    for name in (
                        "playback_status",
                        "played_ms",
                        "queued_ms",
                        "fully_rendered_text",
                    )
                }
            length = sum(len(item["content"]) for item in pair)
            if (
                used + length > self.char_budget
                or len(messages) + 2 > self.history_limit * 2
            ):
                dropped += 1
                continue
            used += length
            messages = pair + messages
            tasks.extend(response.get("source_task_ids", []))
        for task_id in tasks:
            result = self.repository.result(task_id)
            if result and result.result_payload.get("knowledge_key"):
                keys.append(result.result_payload["knowledge_key"])
        return {
            "provider_type": "bounded_session",
            "version": "bounded-session-v1",
            "session_id": session_id,
            "messages": messages,
            "recent_knowledge_keys": list(dict.fromkeys(keys))[:8],
            "relevant_task_ids": tasks[:16],
            "truncation": {
                "dropped_pairs": dropped,
                "characters": used,
                "character_budget": self.char_budget,
                "history_limit": self.history_limit,
            },
            "personal_memory": "unavailable",
        }
