"""Domain-independent capability, matching and verified-result boundaries."""

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class PluginContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CapabilityDefinition(PluginContract):
    capability_id: str
    display_name: str
    description: str
    capability_version: str = "1.0.0"
    plugin_id: str
    enabled: bool = True
    supported_domains: list[str] = Field(default_factory=list)
    supported_operations: list[str] = Field(default_factory=list)
    input_schema: dict[str, JsonValue] = Field(default_factory=dict)
    output_schema: dict[str, JsonValue] = Field(default_factory=dict)
    execution_type: Literal[
        "READ_ONLY", "LOCAL_WRITE", "EXTERNAL_WRITE", "LONG_RUNNING", "CONVERSATIONAL"
    ] = "READ_ONLY"
    requires_committed_turn: bool = True
    requires_approval: bool = False
    handler_identifier: str
    timeout_policy: dict[str, JsonValue] = Field(default_factory=lambda: {"seconds": 5})
    retry_policy: dict[str, JsonValue] = Field(
        default_factory=lambda: {"max_attempts": 1}
    )
    documentation_reference: str


class MatchCandidate(PluginContract):
    knowledge_key: str
    canonical_question: str
    score: float
    method: str
    matched_terms: list[str] = Field(default_factory=list)
    reason: str = ""


class MatchResult(PluginContract):
    outcome: Literal[
        "EXACT_MATCH",
        "ALIAS_MATCH",
        "SEMANTIC_MATCH",
        "AMBIGUOUS_MATCH",
        "NO_MATCH",
        "UNSUPPORTED_CAPABILITY",
    ]
    normalized_query: str
    accepted_key: str | None = None
    capability_id: str | None = None
    parameters: dict[str, JsonValue] = Field(default_factory=dict)
    candidates: list[MatchCandidate] = Field(default_factory=list)
    rejected_candidates: list[str] = Field(default_factory=list)
    matching_method: str
    decision_reason: str
    catalogue_version: str | None = None
    thresholds: dict[str, float] = Field(default_factory=dict)
    latency_ms: float = Field(ge=0)
    hint_rejection_reason: str | None = None
    semantic_disambiguation: dict[str, JsonValue] | None = None


class CapabilityContext(PluginContract):
    plugin_id: str
    enabled: bool
    catalogue_id: str | None = None
    catalogue_version: str | None = None
    scope: str = ""
    review_status: str = ""
    capabilities: list[CapabilityDefinition] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    supported_names: list[str] = Field(default_factory=list)
    canonical_questions: dict[str, str] = Field(default_factory=dict)
    boundaries: list[str] = Field(default_factory=list)


class VerifiedResult(PluginContract):
    capability_id: str
    plugin_id: str
    handler_version: str = "1.0.0"
    catalogue_version: str
    knowledge_key: str | None = None
    canonical_question: str | None = None
    answer: str | None = None
    aliases: list[str] = Field(default_factory=list)
    evidence_refs: list[dict[str, JsonValue]] = Field(default_factory=list)
    source_review_status: str
    experimental: bool = False
    verified: bool = True
    verification_basis: str = "Validated retrieval from the pinned local catalogue; source claims were not independently reviewed."
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class DomainPlugin(Protocol):
    plugin_id: str
    enabled: bool

    def context(self) -> CapabilityContext: ...

    def match(
        self,
        text: str,
        semantic: dict | BaseModel | None = None,
        catalogue_version: str | None = None,
    ) -> MatchResult: ...

    def execute(
        self, capability_id: str, parameters: dict, catalogue_version: str | None = None
    ) -> VerifiedResult: ...
