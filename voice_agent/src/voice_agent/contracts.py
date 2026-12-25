from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

NON_FINAL_UNDERSTANDING_ERROR = "Provisional understanding cannot commit a turn."
VOICE_FINAL_TIMEOUT = "Final audio interpretation did not finish in time. Nothing was saved; please try again."
PAUSE_NOT_CONFIRMED = "Long pause: no complete request was confirmed."
VOICE_REFERENCE_REQUIRED = (
    "A reference needs clarification before a voice turn can commit."
)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VADInterval(Contract):
    start: float = Field(strict=True, ge=0, allow_inf_nan=False)
    end: float = Field(strict=True, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("A speech interval must end after it starts.")
        return self


class VADResult(Contract):
    segments: list[VADInterval]

    @model_validator(mode="after")
    def within_audio(self, info: ValidationInfo):
        duration = (info.context or {}).get("audio_duration")
        if duration is not None and any(
            segment.end > duration for segment in self.segments
        ):
            raise ValueError("A speech interval extends beyond the submitted audio.")
        return self


class VoiceProposal(Contract):
    """Extraction only. Response composition belongs to the response layer."""

    operation: Literal["add", "revise", "drop", "no_change"]
    objective: str | None = Field(default=None, max_length=240)
    heard_fragment: str | None = Field(
        default=None,
        max_length=240,
        description="Clearly heard meaning from this chunk, without completing or answering it.",
    )
    acknowledgment: str | None = Field(
        default=None,
        max_length=96,
        json_schema_extra={"deprecated": True},
        description="Legacy suggestion only; new hearing prompts leave speech to the response layer.",
    )


class VoiceObjectiveDetails(Contract):
    """Optional evidence from the spoken request, not tool results or task inputs."""

    entities: dict[str, Any] | None = Field(default=None, max_length=12)
    parameters: dict[str, Any] | None = Field(default=None, max_length=12)
    constraints: list[str] | None = Field(default=None, max_length=12)
    dependencies: list[str] | None = Field(default=None, max_length=12)

    def grounded_fields(self, keep: bool) -> dict[str, Any]:
        return {
            "entities": (self.entities or {}) if keep else {},
            "parameters": (self.parameters or {}) if keep else {},
            "constraints": (self.constraints or []) if keep else [],
            "dependencies": (self.dependencies or []) if keep else [],
        }


class PauseUnderstanding(VoiceObjectiveDetails):
    completed: bool = Field(strict=True)
    objectives: list[str] | None = Field(default=None, max_length=12)
    objective: str | None = Field(default=None, max_length=320)


class SemanticUnderstandingState(Contract):
    speech_act: str
    intent: str
    objectives: list[str]
    entities: dict[str, Any]
    parameters: dict[str, Any]
    constraints: list[str]
    dependencies: list[str]
    corrections: list[str]
    ambiguities: list[str]
    references: list[str] = Field(default_factory=list)
    domain_relevance: Literal[
        "IN_DOMAIN", "POTENTIALLY_IN_DOMAIN", "OUT_OF_DOMAIN", "UNKNOWN"
    ] = "UNKNOWN"
    candidate_capability_ids: list[str] = Field(default_factory=list)
    context_provenance: dict = Field(default_factory=dict)
    understanding_status: Literal["PROVISIONAL", "FINAL"] = "FINAL"
    domain_extensions: dict = Field(default_factory=dict)


class LiveFinalUnderstanding(VoiceObjectiveDetails):
    turn_shape: Literal["single", "addition", "correction"] = "single"
    speech_act: Literal[
        "question", "request", "statement", "incomplete", "clarification_needed"
    ]
    objectives: list[str] = Field(max_length=12)


class Settings(Contract):
    version: int = 1
    deployment_id: str | None = None
    text_deployment_id: str | None = None
    plugin_enabled: bool = True
    engagement_enabled: bool = False
    partial_understanding_enabled: bool = False
    partial_understanding_interval_seconds: float = Field(default=5, ge=2, le=30)
    partial_understanding_min_audio_seconds: float = Field(default=2, ge=1, le=10)
    context_history_limit: int = Field(default=6, ge=0, le=20)
    context_char_budget: int = Field(default=10000, ge=1000, le=24000)
    event_transport: Literal["redis", "inprocess"] = "redis"
    context_provider: Literal["empty", "fixture"] = "empty"
    fixture_id: Literal["travel"] = "travel"
    timeout_seconds: int = Field(default=90, ge=5, le=180)
    temperature: float = Field(default=0, ge=0, le=1)
    max_tokens: int = Field(default=1500, ge=256, le=4096)
    raw_audio_retention: Literal[False] = False
    max_audio_seconds: int = Field(default=30, ge=1, le=30)
    minimum_pause_seconds: float = Field(default=1.0, ge=0.5, le=5)
    turn_completion_threshold: float = Field(default=0.7, ge=0, le=1)


class Input(Contract):
    text: str | None = Field(default=None, max_length=16000)
    audio: str | None = Field(default=None, max_length=5600000)
    deployment_id: str | None = None
    boundary: Literal["text_submit", "manual_stop", "upload", "automatic_turn"] = (
        "text_submit"
    )


class ModelTest(Input):
    capability: Literal["chat", "vad", "turn_completion", "turn_projection"] = "chat"


class TraceEvent(Contract):
    schema_version: int = 1
    sequence: int | None = None
    event_id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    correlation_id: str
    causation_id: str | None = None
    session_id: str
    thread_id: str
    turn_id: str
    request_id: str
    component_id: str
    graph_node_id: str | None = None
    module_id: str = "module-1"
    invocation_index: int = 1
    producer_id: str = "studio"
    producer_sequence: int
    turn_revision: int = 1
    event_type: str
    execution_status: str
    monotonic_start: float
    monotonic_end: float
    wall_clock_timestamp: str
    state_version_before: int
    state_version_after: int
    state_before: dict = Field(default_factory=dict)
    state_after: dict = Field(default_factory=dict)
    state_diff: dict = Field(default_factory=dict)
    input: dict = Field(default_factory=dict)
    output: dict = Field(default_factory=dict)
    error_metadata: dict | None = None


class ModelContext(Contract):
    version: str
    conversation_history: list[dict] = Field(default_factory=list)
    thread_state: dict = Field(default_factory=dict)
    active_tasks: list[dict] = Field(default_factory=list)
    pending_approvals: list[dict] = Field(default_factory=list)
    user_preferences: dict = Field(default_factory=dict)
    personal_memory: dict = Field(default_factory=dict)


class ModelCapabilities(Contract):
    name: str
    deployment_id: str | None = None
    model_id: str | None = None
    version: str | None = None
    runtime: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    modalities: dict = Field(default_factory=dict)
    registry_ready: bool = False
    status: Literal[
        "available", "unavailable", "unknown", "unsupported", "not configured"
    ] = "unknown"
    status_reason: str | None = None
    verification: dict | None = None
    incremental_prefill: str = "unsupported"
    cache_reuse: str = "unsupported"


class NeuralContextReference(Contract):
    status: Literal["unsupported"] = "unsupported"
    reason: str = "The gateway adapter exposes no reusable neural context handle."


class CommittedUnderstandingState(Contract):
    turn_id: str
    trace_id: str
    request_id: str
    session_id: str
    semantic: SemanticUnderstandingState
    context_version: str
    configuration_version: int
    model: ModelCapabilities
    commitment_status: Literal["committed"] = "committed"
    created_at: str
    input_mode: Literal["text", "audio"]
    audio_duration: float | None = None
    end_to_commit_latency_ms: int
    boundary: Literal["text_submit", "manual_stop", "upload", "automatic_turn"]
    audio_retained: Literal[False] = False
    turn_revision: int = 1
    call_draft_id: str | None = Field(default=None, min_length=1, max_length=100)
    latency_ms: float
    response_epoch: int | None = Field(default=None, ge=0)
    prompt_references: dict = Field(default_factory=dict)
    capability_context_version: str | None = None


class ExecutionResult(Contract):
    trace_id: str
    request_id: str
    turn: CommittedUnderstandingState | None = None
    error: str | None = None


class SessionRecord(Contract):
    id: str
    created_at: str
    status: Literal["idle", "processing", "closed"]


class StateMutation(Contract):
    before: Any = None
    after: Any = None
    operation: Literal["added", "removed", "modified"]


class EventEnvelope(Contract):
    type: Literal["event"] = "event"
    schema_version: Literal[1] = 1
    event: TraceEvent
    sequence: int
