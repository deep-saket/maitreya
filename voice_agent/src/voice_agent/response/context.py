"""Replaceable bounded session context. Publication is distinct from receipt."""

import json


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
