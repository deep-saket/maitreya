"""SQLite owner of immutable catalogue snapshots and the active-version pointer."""

import hashlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from pydantic import Field

from voice_agent.plugins.base import PluginContract

from .catalogue_importer import (
    VERSION,
    Catalogue,
    CatalogueError,
    content_hash,
    parse_catalogue,
    seed_path,
)


class EntryPatch(PluginContract):
    question: str | None = Field(default=None, min_length=1, max_length=4000)
    answer: str | None = Field(default=None, min_length=1, max_length=20000)
    aliases: list[str] | None = Field(default=None, max_length=100)
    enabled: bool | None = None


class DerivedCatalogueRequest(PluginContract):
    base_version: str = Field(pattern=VERSION)
    catalogue_version: str = Field(pattern=VERSION)
    entries: dict[str, EntryPatch] = Field(min_length=1, max_length=10000)


def synchronized(method):
    from functools import wraps

    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)

    return guarded


class KnowledgeRepository:
    def __init__(
        self,
        path: str | Path | sqlite3.Connection,
        catalogue_id="audio_llm_research_demo",
    ):
        self.catalogue_id = catalogue_id
        self._owns_connection = not isinstance(path, sqlite3.Connection)
        self.db = (
            sqlite3.connect(str(path), check_same_thread=False)
            if self._owns_connection
            else path
        )
        self.db.row_factory = sqlite3.Row
        self.lock = RLock()
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS demo_catalogue_versions(
            catalogue_id TEXT NOT NULL, version TEXT NOT NULL, content_hash TEXT NOT NULL,
            source_hash TEXT NOT NULL, source_filename TEXT NOT NULL, document TEXT NOT NULL,
            original_json BLOB NOT NULL, immutable INTEGER NOT NULL, parent_version TEXT,
            experimental INTEGER NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(catalogue_id,version)
        );
        CREATE TABLE IF NOT EXISTS demo_catalogue_active(catalogue_id TEXT PRIMARY KEY,version TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS demo_catalogue_activations(
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,catalogue_id TEXT NOT NULL,
            version TEXT NOT NULL, previous_version TEXT, created_at TEXT NOT NULL
        );
        """)
        self.db.commit()

    @synchronized
    def close(self):
        if self._owns_connection:
            self.db.close()

    @synchronized
    def import_seed(self, path: Path | None = None) -> dict:
        path = path or seed_path()
        return self.import_catalogue(
            path.read_bytes(), source_filename=path.name, immutable=True
        )

    @synchronized
    def import_catalogue(
        self,
        value: bytes | str | dict,
        source_filename="user-import.json",
        immutable=False,
        parent_version=None,
        experimental=False,
    ) -> dict:
        catalogue, raw = parse_catalogue(value)
        if catalogue.catalogue_id != self.catalogue_id:
            raise CatalogueError("Catalogue ID does not match this isolated plugin")
        digest = content_hash(catalogue)
        version = catalogue.catalogue_version
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT content_hash,immutable FROM demo_catalogue_versions WHERE catalogue_id=? AND version=?",
                (self.catalogue_id, version),
            ).fetchone()
            if row:
                if row["content_hash"] != digest:
                    raise CatalogueError(
                        "Catalogue version already exists with different content; create a new version"
                    )
                return self.metadata(version)
            self.db.execute(
                "INSERT INTO demo_catalogue_versions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.catalogue_id,
                    version,
                    digest,
                    hashlib.sha256(raw).hexdigest(),
                    Path(source_filename).name,
                    catalogue.model_dump_json(),
                    raw,
                    int(immutable),
                    parent_version,
                    int(experimental),
                    datetime.now(UTC).isoformat(),
                ),
            )
            if self.active_version is None:
                self._activate(version)
        return self.metadata(version)

    @property
    @synchronized
    def active_version(self) -> str | None:
        row = self.db.execute(
            "SELECT version FROM demo_catalogue_active WHERE catalogue_id=?",
            (self.catalogue_id,),
        ).fetchone()
        return row["version"] if row else None

    @synchronized
    def _row(self, version: str | None):
        version = version or self.active_version
        row = self.db.execute(
            "SELECT * FROM demo_catalogue_versions WHERE catalogue_id=? AND version=?",
            (self.catalogue_id, version),
        ).fetchone()
        if not row:
            raise CatalogueError("Catalogue version not found")
        return row

    @synchronized
    def catalogue(self, version: str | None = None) -> Catalogue:
        return Catalogue.model_validate_json(self._row(version)["document"])

    @synchronized
    def original(self, version: str) -> bytes:
        return bytes(self._row(version)["original_json"])

    @synchronized
    def metadata(self, version: str | None = None) -> dict:
        row = self._row(version)
        catalogue = Catalogue.model_validate_json(row["document"])
        return {
            "catalogue_id": catalogue.catalogue_id,
            "catalogue_version": catalogue.catalogue_version,
            "schema_version": catalogue.schema_version,
            "scope": catalogue.scope,
            "review_status": catalogue.review_status,
            "content_hash": row["content_hash"],
            "source_hash": row["source_hash"],
            "source_filename": row["source_filename"],
            "immutable": bool(row["immutable"]),
            "parent_version": row["parent_version"],
            "experimental": bool(row["experimental"]),
            "question_count": len(catalogue.entries),
            "source_count": len(catalogue.sources),
            "created_at": row["created_at"],
            "active": row["version"] == self.active_version,
        }

    @synchronized
    def versions(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT version FROM demo_catalogue_versions WHERE catalogue_id=? ORDER BY created_at,version",
            (self.catalogue_id,),
        ).fetchall()
        return [self.metadata(row["version"]) for row in rows]

    @synchronized
    def derive(self, request: DerivedCatalogueRequest) -> dict:
        if request.catalogue_version == request.base_version:
            raise CatalogueError("Derived catalogue requires a new version")
        catalogue = self.catalogue(request.base_version).model_dump(mode="json")
        catalogue["catalogue_version"] = request.catalogue_version
        for key, patch in request.entries.items():
            if key not in catalogue["entries"]:
                raise CatalogueError(f"Unknown knowledge key: {key}")
            changes = patch.model_dump(exclude_unset=True)
            if any(value is None for value in changes.values()):
                raise CatalogueError("Entry edits cannot set fields to null")
            catalogue["entries"][key].update(changes)
            if any(field in changes for field in ("question", "answer", "aliases")):
                catalogue["entries"][key]["experimental"] = True
        return self.import_catalogue(
            catalogue,
            source_filename="derived-local.json",
            parent_version=request.base_version,
            experimental=True,
        )

    @synchronized
    def _activate(self, version):
        previous = self.active_version
        if previous == version:
            return
        self.db.execute(
            "INSERT INTO demo_catalogue_active VALUES(?,?) ON CONFLICT(catalogue_id) DO UPDATE SET version=excluded.version",
            (self.catalogue_id, version),
        )
        self.db.execute(
            "INSERT INTO demo_catalogue_activations(catalogue_id,version,previous_version,created_at) VALUES(?,?,?,?)",
            (self.catalogue_id, version, previous, datetime.now(UTC).isoformat()),
        )

    @synchronized
    def activate(self, version: str) -> dict:
        with self.lock, self.db:
            self._row(version)
            self._activate(version)
        return self.metadata(version)

    @synchronized
    def rollback(self, version: str | None = None) -> dict:
        with self.lock, self.db:
            if version is None:
                row = self.db.execute(
                    "SELECT previous_version FROM demo_catalogue_activations WHERE catalogue_id=? AND version=? AND previous_version IS NOT NULL ORDER BY sequence DESC LIMIT 1",
                    (self.catalogue_id, self.active_version),
                ).fetchone()
                if not row:
                    raise CatalogueError("No previous active catalogue version")
                version = row["previous_version"]
            self._row(version)
            self._activate(version)
        return self.metadata(version)

    @synchronized
    def diff(self, version: str, base_version: str) -> dict:
        before = self.catalogue(base_version).model_dump(mode="json")
        after = self.catalogue(version).model_dump(mode="json")
        changes = []
        for key in sorted(set(before["entries"]) | set(after["entries"])):
            left, right = before["entries"].get(key), after["entries"].get(key)
            if left != right:
                changes.append({"knowledge_key": key, "before": left, "after": right})
        metadata_changes = {
            key: {"before": before.get(key), "after": after.get(key)}
            for key in ("scope", "review_status", "sources")
            if before.get(key) != after.get(key)
        }
        return {
            "base_version": base_version,
            "catalogue_version": version,
            "changes": changes,
            "metadata_changes": metadata_changes,
        }

    @synchronized
    def entry(self, key: str, version: str | None = None) -> dict:
        catalogue = self.catalogue(version)
        if key not in catalogue.entries:
            raise CatalogueError("Knowledge key not found")
        entry = catalogue.entries[key]
        return {
            "knowledge_key": key,
            **entry.model_dump(mode="json"),
            "catalogue_version": catalogue.catalogue_version,
            "review_status": catalogue.review_status,
            "provenance": self.metadata(catalogue.catalogue_version),
            "evidence_refs": [
                {
                    **ref.model_dump(),
                    "source": catalogue.sources[ref.source_id].model_dump(mode="json"),
                }
                for ref in entry.evidence_refs
            ],
        }

    @synchronized
    def source(self, source_id: str, version: str | None = None) -> dict:
        catalogue = self.catalogue(version)
        if source_id not in catalogue.sources:
            raise CatalogueError("Source identifier not found")
        return {
            "source_id": source_id,
            **catalogue.sources[source_id].model_dump(mode="json"),
            "knowledge_keys": [
                key
                for key, entry in catalogue.entries.items()
                if any(ref.source_id == source_id for ref in entry.evidence_refs)
            ],
            "catalogue_version": catalogue.catalogue_version,
        }
