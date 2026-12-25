import asyncio
import json
import os
import time
from urllib.parse import urlparse

from redis.asyncio import Redis
from redis.exceptions import RedisError

from voice_agent.storage import now, redact

PREFIX = "voiceagent:v1:"
STREAMS = {
    name: PREFIX + "stream:" + name
    for name in (
        "understanding",
        "committed_turns",
        "task_events",
        "response_events",
        "diagnostics",
    )
}


class EventRuntime:
    """At-least-once delivery; consumers deduplicate using SQLite identities."""

    def __init__(self, store, agent, get_settings, client=None):
        self.store, self.agent, self.get_settings = store, agent, get_settings
        self.tick_lock = asyncio.Lock()
        origin = os.getenv("STUDIO_REDIS_URL", "redis://127.0.0.1:6379/0")
        parsed = urlparse(origin)
        if parsed.scheme not in ("redis", "rediss") or not parsed.hostname:
            raise ValueError("Invalid Redis configuration.")
        if (
            parsed.hostname not in ("localhost", "127.0.0.1", "::1")
            and parsed.scheme != "rediss"
        ):
            raise ValueError("Off-loopback Redis requires TLS.")
        self.client = client or Redis.from_url(
            origin, decode_responses=True, socket_connect_timeout=1, socket_timeout=2
        )
        self.server_identifier = parsed.hostname + ":" + str(parsed.port or 6379)
        self.connected = False
        self.error = None
        self.closed = False
        self.group = "agent-orchestration-v1"
        self.consumer = "studio-" + str(os.getpid())
        self.reclaim_cursor = "0-0"
        self.store.db.executescript(
            """CREATE TABLE IF NOT EXISTS outbox_delivery(event_id TEXT PRIMARY KEY REFERENCES outbox(event_id),attempts INTEGER DEFAULT 0,last_error TEXT,published_at TEXT,redis_id TEXT,processed INTEGER DEFAULT 0);"""
        )
        self.store.db.commit()
        self.info = {}
        self.projection_signature = None
        self.projection_refreshed_at = 0.0

    def kind(self, payload):
        return (
            payload.get("event_type")
            or payload.get("type")
            or ("TURN_COMMITTED" if "semantic" in payload else "DIAGNOSTIC")
        )

    def stream(self, kind):
        if kind == "TURN_COMMITTED":
            return STREAMS["committed_turns"]
        if "RESPONSE" in kind:
            return STREAMS["response_events"]
        if "TASK" in kind:
            return STREAMS["task_events"]
        if "UNDERSTANDING" in kind:
            return STREAMS["understanding"]
        return STREAMS["diagnostics"]

    async def status(self):
        try:
            await self.client.ping()
            self.info = await self.client.info("server")
            memory = await self.client.info("memory")
            self.connected = True
            self.error = None
            return {
                "connected": True,
                "mode": self.get_settings().event_transport,
                "server_identifier": self.server_identifier,
                "version": self.info.get("redis_version"),
                "memory_bytes": memory.get("used_memory"),
                "error": None,
            }
        except (RedisError, OSError):
            self.connected = False
            self.error = (
                "Configured Redis is unavailable; durable events remain in SQLite."
            )
            return {
                "connected": False,
                "mode": self.get_settings().event_transport,
                "server_identifier": self.server_identifier,
                "version": None,
                "memory_bytes": None,
                "error": self.error,
            }

    async def project(self, kind, payload):
        session = payload.get("session_id")
        task = (
            payload.get("task_id")
            or payload.get("task", {}).get("task_id")
            or payload.get("result", {}).get("task_id")
        )
        stamp = {
            "updated_at": now(),
            "source_of_truth": "SQLite",
            "event_type": kind,
            "value": redact(payload),
        }
        if session:
            family = (
                "understanding"
                if kind == "TURN_COMMITTED" or "UNDERSTANDING" in kind
                else "response"
                if "RESPONSE" in kind
                else "live"
            )
            await self.client.set(
                PREFIX + f"session:{session}:{family}", json.dumps(stamp), ex=3600
            )
        if task:
            await self.client.set(
                PREFIX + f"task:{task}:projection", json.dumps(stamp), ex=3600
            )

    async def consume(self, payload):
        if self.kind(payload) != "TURN_COMMITTED":
            return
        turn = payload.get("turn", payload)
        if "semantic" not in turn:
            rows = self.store.rows(
                "SELECT payload FROM turns WHERE id=?", (payload.get("turn_id"),)
            )
            if not rows:
                raise ValueError(
                    "Committed turn is missing; publication not acknowledged."
                )
            turn = json.loads(rows[0]["payload"])
        records = self.store.rows(
            "SELECT input_json FROM traces WHERE id=?", (turn["trace_id"],)
        )
        input_text = (
            json.loads(records[0]["input_json"]).get("text") if records else None
        )
        await self.agent.consume(turn, input_text=input_text)

    async def tick(self):
        async with self.tick_lock:
            await self._tick()

    async def _tick(self):
        mode = self.get_settings().event_transport
        if mode == "redis":
            state = await self.status()
            if not state["connected"]:
                return
            if not await self.client.exists(PREFIX + "runtime:initialized"):
                self.projection_signature = None
                self.reclaim_cursor = "0-0"
                # Redis lost ephemeral state: reconcile durable, not-yet-processed publication.
                self.store.write(
                    "UPDATE outbox_delivery SET redis_id=NULL,published_at=NULL WHERE processed=0"
                )
                await self.client.set(PREFIX + "runtime:initialized", now())
                # Keep the newest bounded slice, but replay it oldest first:
                # each family has one key per session, so the latest record wins.
                for turn in reversed(self.store.turns()[:50]):
                    await self.project("TURN_COMMITTED", turn)
                for table, kind in (
                    ("task_records", "TASK_SNAPSHOT"),
                    ("response_records", "RESPONSE_SNAPSHOT"),
                ):
                    records = self.store.rows(
                        f'SELECT payload FROM "{table}" ORDER BY rowid DESC LIMIT 100'
                    )
                    for record in reversed(records):
                        await self.project(kind, json.loads(record["payload"]))
            references = self.store.rows(
                "SELECT prompt_id,version FROM active_prompt_references ORDER BY prompt_id"
            )
            signature = (
                self.get_settings().version,
                tuple((r["prompt_id"], r["version"]) for r in references),
            )
            if (
                signature != self.projection_signature
                or time.monotonic() - self.projection_refreshed_at >= 1800
            ):
                for reference in references:
                    await self.client.set(
                        PREFIX + f"prompt:{reference['prompt_id']}:active",
                        json.dumps(
                            {
                                **reference,
                                "updated_at": now(),
                                "source_of_truth": "SQLite",
                            }
                        ),
                        ex=3600,
                    )
                await self.client.set(
                    PREFIX + "configuration:active",
                    self.get_settings().model_dump_json(),
                    ex=3600,
                )
                self.projection_signature = signature
                self.projection_refreshed_at = time.monotonic()
            try:
                await self.client.xgroup_create(
                    STREAMS["committed_turns"], self.group, id="0-0", mkstream=True
                )
                self.reclaim_cursor = "0-0"
            except RedisError as e:
                if "BUSYGROUP" not in str(e):
                    raise
        rows = self.store.rows(
            "SELECT o.*,d.redis_id,d.processed,COALESCE(d.attempts,0) attempts FROM outbox o LEFT JOIN outbox_delivery d ON d.event_id=o.event_id WHERE COALESCE(d.processed,0)=0 AND COALESCE(d.attempts,0)<5 ORDER BY o.rowid LIMIT 50"
        )
        for row in rows:
            payload = redact(json.loads(row["payload"]))
            kind = self.kind(payload)
            self.store.write(
                "INSERT OR IGNORE INTO outbox_delivery(event_id) VALUES(?)",
                (row["event_id"],),
            )
            try:
                if mode == "inprocess":
                    await self.consume(payload)
                    self.store.write(
                        "UPDATE outbox_delivery SET processed=1,published_at=?,last_error=NULL WHERE event_id=?",
                        (now(), row["event_id"]),
                    )
                    self.store.write(
                        "UPDATE outbox SET status='processed_inprocess' WHERE event_id=?",
                        (row["event_id"],),
                    )
                else:
                    if row["redis_id"] and not await self.client.xrange(
                        self.stream(kind),
                        min=row["redis_id"],
                        max=row["redis_id"],
                        count=1,
                    ):
                        row["redis_id"] = None
                    if row["redis_id"]:
                        continue
                    id = await self.client.xadd(
                        self.stream(kind),
                        {
                            "event_id": row["event_id"],
                            "event_type": kind,
                            "payload": json.dumps(payload),
                        },
                        maxlen=10000,
                        approximate=True,
                    )
                    await self.project(kind, payload)
                    self.store.write(
                        "UPDATE outbox_delivery SET redis_id=?,published_at=?,last_error=NULL,processed=? WHERE event_id=?",
                        (id, now(), int(kind != "TURN_COMMITTED"), row["event_id"]),
                    )
                    self.store.write(
                        "UPDATE outbox SET status='published' WHERE event_id=?",
                        (row["event_id"],),
                    )
            except Exception:  # noqa: BLE001 — all delivery failures share the durable retry budget
                self.store.write(
                    "UPDATE outbox_delivery SET attempts=attempts+1,last_error=? WHERE event_id=?",
                    (
                        "Delivery failed; inspect committed state and retry through recovery.",
                        row["event_id"],
                    ),
                )
        if mode == "redis":
            pending = await self.client.xautoclaim(
                STREAMS["committed_turns"],
                self.group,
                self.consumer,
                min_idle_time=30000,
                start_id=self.reclaim_cursor,
                count=20,
            )
            self.reclaim_cursor = pending[0]
            entries = list(pending[1])
            fresh = await self.client.xreadgroup(
                self.group, self.consumer, {STREAMS["committed_turns"]: ">"}, count=20
            )
            for _, messages in fresh:
                entries.extend(messages)
            for id, fields in entries:
                attempts = self.store.rows(
                    "SELECT attempts FROM outbox_delivery WHERE event_id=?",
                    (fields["event_id"],),
                )
                if attempts and attempts[0]["attempts"] >= 5:
                    self.error = "An event exhausted five attempts and remains pending for explicit retry."
                    continue
                try:
                    await self.consume(json.loads(fields["payload"]))
                    self.store.write(
                        "UPDATE outbox_delivery SET processed=1,last_error=NULL WHERE event_id=?",
                        (fields["event_id"],),
                    )
                    await self.client.xack(STREAMS["committed_turns"], self.group, id)
                except Exception:  # noqa: BLE001 — failed consumers remain pending with bounded attempts
                    self.store.write(
                        "UPDATE outbox_delivery SET attempts=attempts+1,last_error=? WHERE event_id=?",
                        (
                            "Consumer failed; message remains pending for bounded recovery.",
                            fields["event_id"],
                        ),
                    )
                    self.error = "An event remains pending; inspect stream and authoritative records."

    async def run(self):
        while not self.closed:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — durable transport supervisor keeps failed work pending
                self.connected = False
                self.error = "Coordination worker is degraded; SQLite records remain authoritative."
            await asyncio.sleep(1)

    async def close(self):
        self.closed = True
        await self.client.aclose()
