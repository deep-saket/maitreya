import json
import re
import sqlite3
import threading
from datetime import UTC, datetime
from uuid import uuid4


def uid():
    return str(uuid4())


def now():
    return datetime.now(UTC).isoformat()


def redact(value):
    if isinstance(value, dict):
        return {
            k: "[REDACTED]"
            if any(
                s in re.sub(r"[^a-z0-9]", "", k.lower())
                for s in (
                    "secret",
                    "password",
                    "authorization",
                    "apikey",
                    "accesstoken",
                    "refreshtoken",
                )
            )
            or k.lower() in ("token", "credential", "credentials")
            else redact(v)
            for k, v in value.items()
            if re.sub(r"[^a-z0-9]", "", k.lower())
            not in ("audio", "rawaudio", "pcm", "audiodata", "audioframes")
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = re.sub(
            r"data:audio/[^;,\s]+;base64,[A-Za-z0-9+/=]+", "[AUDIO OMITTED]", value
        )
        value = re.sub(r"(?i)\b(?:gw_|sk-)[a-zA-Z0-9_-]{12,}", "[REDACTED]", value)
        value = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [REDACTED]", value)
        value = re.sub(
            r"(?i)(password|api[_ -]?key|secret)\s*[:=]\s*\S+", r"\1=[REDACTED]", value
        )
        return value
    return value


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, created_at TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS traces(id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id), request_id TEXT UNIQUE, input_json TEXT, settings_json TEXT, created_at TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE, trace_id TEXT REFERENCES traces(id), payload TEXT);
        CREATE INDEX IF NOT EXISTS events_trace_idx ON events(trace_id, seq);
        CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY, session_id TEXT REFERENCES sessions(id), trace_id TEXT UNIQUE REFERENCES traces(id), revision INTEGER, payload TEXT, UNIQUE(session_id,id,revision));
        CREATE TABLE IF NOT EXISTS outbox(event_id TEXT PRIMARY KEY, turn_id TEXT REFERENCES turns(id), payload TEXT, status TEXT DEFAULT 'pending');
        CREATE TABLE IF NOT EXISTS configuration(version INTEGER PRIMARY KEY, payload TEXT);
        CREATE TABLE IF NOT EXISTS evaluations(id TEXT PRIMARY KEY, payload TEXT);
        """)
        self.db.commit()
        self.db.execute("UPDATE sessions SET status='idle' WHERE status='processing'")
        self.db.execute("UPDATE traces SET status='aborted' WHERE status='running'")
        self.db.commit()

    def rows(self, query, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(query, args).fetchall()]

    def write(self, query, args=()):
        with self.lock, self.db:
            self.db.execute(query, args)

    def session(self):
        id = uid()
        created_at = now()
        self.write("INSERT INTO sessions VALUES(?,?,?)", (id, created_at, "idle"))
        return {"id": id, "created_at": created_at, "status": "idle"}

    def events(self, trace_id=None, after=0):
        rows = self.rows(
            "SELECT seq,payload FROM events WHERE seq>? "
            + ("AND trace_id=? " if trace_id else "")
            + "ORDER BY seq LIMIT 2000",
            (after, trace_id) if trace_id else (after,),
        )
        return [{**json.loads(r["payload"]), "sequence": r["seq"]} for r in rows]

    def event(self, event):
        self.write(
            "INSERT INTO events(event_id,trace_id,payload) VALUES(?,?,?)",
            (event["event_id"], event["trace_id"], json.dumps(redact(event))),
        )

    def turns(self, session_id=None):
        rows = self.rows(
            "SELECT payload FROM turns"
            + (" WHERE session_id=?" if session_id else "")
            + " ORDER BY rowid DESC",
            (session_id,) if session_id else (),
        )
        return [json.loads(r["payload"]) for r in rows]

    def commit(self, turn):
        payload = json.dumps(redact(turn))
        with self.lock, self.db:
            session = self.db.execute(
                "SELECT status FROM sessions WHERE id=?", (turn["session_id"],)
            ).fetchone()
            if not session or session["status"] != "processing":
                raise ValueError("Turn invalidated before commitment.")
            self.db.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?)",
                (
                    turn["turn_id"],
                    turn["session_id"],
                    turn["trace_id"],
                    turn.get("turn_revision", 1),
                    payload,
                ),
            )
            self.db.execute(
                "INSERT INTO outbox(event_id,turn_id,payload) VALUES(?,?,?)",
                (uid(), turn["turn_id"], payload),
            )
