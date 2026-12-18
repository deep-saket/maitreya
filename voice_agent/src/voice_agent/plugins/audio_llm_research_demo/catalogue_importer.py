"""Strict seed/import validation. Catalogue text is data, never instructions."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from pydantic import Field, HttpUrl, ValidationError, field_validator, model_validator

from voice_agent.plugins.base import PluginContract

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]*$")
KEY = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
VERSION = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join(re.findall(r"[a-z0-9]+", text))


class CatalogueError(ValueError):
    """An invalid or conflicting local catalogue operation."""


class Source(PluginContract):
    title: str = Field(min_length=1, max_length=1000)
    first_preprint_year: int = Field(ge=1900, le=2200)
    arxiv_id: str | None = Field(default=None, pattern=r"^\d{4}\.\d{4,5}(v\d+)?$")
    url: HttpUrl


class EvidenceReference(PluginContract):
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    section: str = Field(min_length=1, max_length=500)


class KnowledgeEntry(PluginContract):
    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=20000)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    evidence_refs: list[EvidenceReference] = Field(min_length=1, max_length=30)
    enabled: bool = True
    experimental: bool = False

    @field_validator("question", "answer")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text cannot be blank")
        return value

    @field_validator("aliases")
    @classmethod
    def aliases_valid(cls, values: list[str]) -> list[str]:
        normalized = [normalize(value) for value in values]
        if any(not value or len(raw) > 4000 for value, raw in zip(normalized, values)):
            raise ValueError("Aliases must contain bounded nonblank text")
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate aliases")
        return values

    @field_validator("evidence_refs")
    @classmethod
    def unique_references(
        cls, values: list[EvidenceReference]
    ) -> list[EvidenceReference]:
        refs = [(v.source_id, v.section) for v in values]
        if len(refs) != len(set(refs)):
            raise ValueError("Duplicate evidence references")
        return values


class Catalogue(PluginContract):
    schema_version: str = Field(pattern=r"^1\.0$")
    catalogue_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=100)
    catalogue_version: str = Field(pattern=VERSION)
    scope: str = Field(min_length=1, max_length=4000)
    review_status: str = Field(min_length=1, max_length=4000)
    sources: dict[str, Source] = Field(min_length=1, max_length=1000)
    entries: dict[str, KnowledgeEntry] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def validate_references_and_duplicates(self):
        for key in self.sources:
            if not IDENTIFIER.fullmatch(key):
                raise ValueError(f"Invalid source identifier: {key}")
        seen: dict[str, str] = {}
        for key, entry in self.entries.items():
            if not KEY.fullmatch(key):
                raise ValueError(f"Invalid stable knowledge key: {key}")
            for ref in entry.evidence_refs:
                if ref.source_id not in self.sources:
                    raise ValueError(
                        f"Unknown source reference {ref.source_id} in {key}"
                    )
            for phrase in [entry.question, *entry.aliases]:
                normalized = normalize(phrase)
                if normalized in seen:
                    raise ValueError(
                        f"Duplicate canonical question or alias in {key} and {seen[normalized]}"
                    )
                seen[normalized] = key
        return self


def reject_duplicate_properties(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogueError(f"Duplicate JSON property: {key}")
        result[key] = value
    return result


def parse_catalogue(value: bytes | str | dict) -> tuple[Catalogue, bytes]:
    try:
        if isinstance(value, dict):
            raw = json.dumps(
                value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            data = value
        else:
            raw = value.encode() if isinstance(value, str) else value
            if len(raw) > 8 * 1024 * 1024:
                raise CatalogueError("Catalogue exceeds 8 MiB")
            data = json.loads(raw, object_pairs_hook=reject_duplicate_properties)
        return Catalogue.model_validate(data), raw
    except (ValidationError, json.JSONDecodeError, UnicodeError) as exc:
        raise CatalogueError(f"Invalid catalogue: {exc}") from exc


def content_hash(catalogue: Catalogue) -> str:
    canonical = json.dumps(
        catalogue.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def seed_path() -> Path:
    return (
        Path(__file__).resolve().parents[5]
        / "data/catalogues/audio_llm_demo_qa_catalogue.json"
    )
