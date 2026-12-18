"""SQLite authority. Every lifecycle/result mutation and its outbox row are atomic."""

import hashlib
import json
from contextlib import nullcontext

from voice_agent.storage import now, redact, uid

from .schemas import TaskRecord, TaskResult


class TaskRepository:
    def __init__(self, store):
        self.store = store
        self.db = store.db
        with self.guard(), self.db:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS agent_requests(request_id TEXT PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, session_id TEXT NOT NULL, turn_id TEXT NOT NULL, revision INTEGER NOT NULL, response_epoch INTEGER NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS processed_events(event_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, processed_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS task_records(task_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, session_id TEXT NOT NULL, status TEXT NOT NULL, idempotency_key TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS task_session_idx ON task_records(session_id,status);
            CREATE TABLE IF NOT EXISTS task_results(result_id TEXT PRIMARY KEY, task_id TEXT UNIQUE NOT NULL REFERENCES task_records(task_id), payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS task_lifecycle_events(event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES task_records(task_id), payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS agent_session_epochs(session_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, turn_id TEXT, revision INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS response_records(response_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, session_id TEXT NOT NULL, response_epoch INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(request_id,response_epoch));
            """)

    def guard(self):
        return getattr(self.store, "lock", nullcontext())

    def _event(self, turn_id, kind, payload, event_id=None):
        event_id = event_id or uid()
        self.db.execute(
            "INSERT OR IGNORE INTO outbox(event_id,turn_id,payload) VALUES(?,?,?)",
            (
                event_id,
                turn_id,
                json.dumps(
                    redact({"event_id": event_id, "event_type": kind, **payload})
                ),
            ),
        )

    def verify_committed(self, turn):
        rows = self.store.rows(
            "SELECT payload FROM turns WHERE id=? AND session_id=? AND revision=?",
            (turn["turn_id"], turn["session_id"], turn.get("turn_revision", 1)),
        )
        if not rows:
            raise ValueError(
                "Module 2 accepts only persisted committed turn revisions."
            )
        persisted = json.loads(rows[0]["payload"])
        if (
            persisted.get("request_id") != turn["request_id"]
            or persisted.get("semantic") != turn["semantic"]
        ):
            raise ValueError(
                "Committed request identity or semantic state does not match SQLite."
            )
        return persisted

    def begin(self, turn, event_id):
        with self.guard(), self.db:
            old = self.db.execute(
                "SELECT payload FROM agent_requests WHERE request_id=?",
                (turn["request_id"],),
            ).fetchone()
            if old:
                request = json.loads(old[0])
                if (
                    request["event_id"] != event_id
                    or request["turn_id"] != turn["turn_id"]
                    or request["turn_revision"] != turn.get("turn_revision", 1)
                ):
                    raise ValueError(
                        "Request identity reused with a different committed event."
                    )
                return request
            epoch = turn.get("response_epoch")
            if epoch is None:
                epoch = self.invalidate(
                    turn["session_id"],
                    turn["turn_id"],
                    turn.get("turn_revision", 1),
                    transaction=False,
                )
            request = {**turn, "event_id": event_id, "response_epoch": epoch}
            self.db.execute(
                "INSERT INTO agent_requests VALUES(?,?,?,?,?,?,?)",
                (
                    turn["request_id"],
                    event_id,
                    turn["session_id"],
                    turn["turn_id"],
                    turn.get("turn_revision", 1),
                    epoch,
                    json.dumps(redact(request)),
                ),
            )
            return request

    def invalidate(self, session_id, turn_id=None, revision=1, transaction=True):
        if transaction:
            with self.guard(), self.db:
                return self.invalidate(session_id, turn_id, revision, transaction=False)
        row = self.db.execute(
            "SELECT epoch FROM agent_session_epochs WHERE session_id=?", (session_id,)
        ).fetchone()
        epoch = (row[0] if row else 0) + 1
        self.db.execute(
            "INSERT INTO agent_session_epochs VALUES(?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET epoch=excluded.epoch,turn_id=excluded.turn_id,revision=excluded.revision",
            (session_id, epoch, turn_id, revision or 1),
        )
        return epoch

    def epoch(self, session_id):
        row = self.db.execute(
            "SELECT epoch FROM agent_session_epochs WHERE session_id=?", (session_id,)
        ).fetchone()
        return row[0] if row else 0

    def processed(self, event_id):
        return bool(
            self.db.execute(
                "SELECT 1 FROM processed_events WHERE event_id=?", (event_id,)
            ).fetchone()
        )

    def mark_processed(self, request):
        with self.guard(), self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO processed_events VALUES(?,?,?)",
                (request["event_id"], request["request_id"], now()),
            )

    def create(self, request, objective):
        identity = [
            request["request_id"],
            request["turn_id"],
            request.get("turn_revision", 1),
            objective.objective_id,
            objective.capability_id,
            objective.capability_version,
        ]
        key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        with self.guard(), self.db:
            old = self.db.execute(
                "SELECT payload FROM task_records WHERE idempotency_key=?", (key,)
            ).fetchone()
            if old:
                return TaskRecord.model_validate_json(old[0])
            task = TaskRecord(
                task_id=uid(),
                request_id=request["request_id"],
                session_id=request["session_id"],
                thread_id=request.get("thread_id", request["session_id"]),
                turn_id=request["turn_id"],
                turn_revision=request.get("turn_revision", 1),
                objective_id=objective.objective_id,
                capability_id=objective.capability_id,
                capability_version=objective.capability_version,
                input_payload={
                    **objective.parameters,
                    "catalogue_version": objective.match.get("catalogue_version"),
                },
                dependency_ids=objective.dependency_ids,
                idempotency_key=key,
                created_at=now(),
                updated_at=now(),
            )
            self.db.execute(
                "INSERT INTO task_records VALUES(?,?,?,?,?,?)",
                (
                    task.task_id,
                    task.request_id,
                    task.session_id,
                    task.status,
                    task.idempotency_key,
                    task.model_dump_json(),
                ),
            )
            self._history(task, "TASK_CREATED")
            return task

    def _history(self, task, kind):
        event_id = uid()
        payload = {
            "task_id": task.task_id,
            "task_version": task.task_version,
            "status": task.status,
            "at": now(),
            "error_metadata": task.error_metadata,
        }
        self.db.execute(
            "INSERT INTO task_lifecycle_events VALUES(?,?,?)",
            (event_id, task.task_id, json.dumps(payload)),
        )
        self._event(
            task.turn_id,
            kind,
            {
                "session_id": task.session_id,
                "request_id": task.request_id,
                "task": task.model_dump(),
            },
            event_id,
        )

    def transition(self, task, status, error=None):
        allowed = {
            "PENDING": {"RUNNING", "CANCELLED"},
            "RUNNING": {"RUNNING", "COMPLETED", "FAILED", "CANCELLED"},
        }
        if status not in allowed.get(task.status, set()):
            raise ValueError(f"Invalid task transition {task.status} -> {status}.")
        updated = task.model_copy(
            update={
                "status": status,
                "task_version": task.task_version + 1,
                "updated_at": now(),
                "attempt_count": task.attempt_count + (status == "RUNNING"),
                "error_metadata": error,
            }
        )
        with self.guard(), self.db:
            changed = self.db.execute(
                "UPDATE task_records SET status=?,payload=? WHERE task_id=? AND payload=?",
                (
                    status,
                    updated.model_dump_json(),
                    task.task_id,
                    task.model_dump_json(),
                ),
            ).rowcount
            if changed != 1:
                raise ValueError("Concurrent task revision rejected.")
            self._history(updated, "TASK_" + status)
        return updated

    def finish(self, task, result: TaskResult):
        with self.guard(), self.db:
            old = self.result(task.task_id)
            if old:
                return self.get(task.task_id), old
            # transition and insertion intentionally share the outer transaction.
            status = result.status
            updated = task.model_copy(
                update={
                    "status": status,
                    "task_version": task.task_version + 1,
                    "updated_at": now(),
                    "error_metadata": result.error_metadata,
                }
            )
            if task.status != "RUNNING":
                raise ValueError("Only a running handler can produce an outcome.")
            changed = self.db.execute(
                "UPDATE task_records SET status=?,payload=? WHERE task_id=? AND payload=?",
                (
                    status,
                    updated.model_dump_json(),
                    task.task_id,
                    task.model_dump_json(),
                ),
            ).rowcount
            if changed != 1:
                raise ValueError("Concurrent result rejected.")
            self.db.execute(
                "INSERT INTO task_results VALUES(?,?,?)",
                (result.result_id, task.task_id, result.model_dump_json()),
            )
            self._history(updated, "TASK_" + status)
            self._event(
                task.turn_id,
                "TASK_RESULT_PERSISTED",
                {
                    "session_id": task.session_id,
                    "request_id": task.request_id,
                    "result": result.model_dump(),
                },
            )
            return updated, result

    def get(self, task_id):
        row = self.db.execute(
            "SELECT payload FROM task_records WHERE task_id=?", (task_id,)
        ).fetchone()
        return TaskRecord.model_validate_json(row[0]) if row else None

    def list(self, session_id=None, status=None, request_id=None):
        filters, args = [], []
        for name, value in (
            ("session_id", session_id),
            ("status", status),
            ("request_id", request_id),
        ):
            if value is not None:
                filters.append(name + "=?")
                args.append(value)
        query = (
            "SELECT payload FROM task_records"
            + (" WHERE " + " AND ".join(filters) if filters else "")
            + " ORDER BY rowid DESC LIMIT 500"
        )
        return [
            TaskRecord.model_validate_json(row[0])
            for row in self.db.execute(query, args)
        ]

    def result(self, task_id):
        row = self.db.execute(
            "SELECT payload FROM task_results WHERE task_id=?", (task_id,)
        ).fetchone()
        return TaskResult.model_validate_json(row[0]) if row else None

    def history(self, task_id):
        return [
            json.loads(row[0])
            for row in self.db.execute(
                "SELECT payload FROM task_lifecycle_events WHERE task_id=? ORDER BY rowid",
                (task_id,),
            )
        ]
