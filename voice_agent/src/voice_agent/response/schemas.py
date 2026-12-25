from typing import Any, Literal

from pydantic import Field

from voice_agent.orchestration.schemas import AgentContract


class ResponseRecord(AgentContract):
    response_id: str
    request_id: str
    session_id: str
    turn_id: str
    turn_revision: int
    response_epoch: int
    response_type: Literal[
        "PROVISIONAL_ENGAGEMENT",
        "GROUNDED_ANSWER",
        "GENERAL_CONVERSATION",
        "CLARIFICATION",
        "UNSUPPORTED_REQUEST",
        "KNOWLEDGE_UNAVAILABLE",
        "ERROR",
    ]
    response_status: Literal[
        "GENERATING", "GENERATED", "COMPLETED", "CANCELLED", "FAILED"
    ]
    text_content: str = ""
    evidence_refs: list[Any] = Field(default_factory=list)
    source_task_ids: list[str] = Field(default_factory=list)
    prompt_version: str | None = None
    model_identifier: str | None = None
    created_at: str
    completed_at: str | None = None
    delivery_status: Literal[
        "GENERATED",
        "PUBLISHED_UI",
        "ACKNOWLEDGED_UI",
        "CANCELLED_BEFORE_PUBLICATION",
        "PARTIALLY_PUBLISHED",
    ] = "GENERATED"
    spoken_delivery: Literal["unavailable"] = "unavailable"
    context_snapshot: dict = Field(default_factory=dict)
    generation_metadata: dict = Field(default_factory=dict)
    error_metadata: dict | None = None


class ResponseAcknowledgment(AgentContract):
    session_id: str


class ResponseCancellation(AgentContract):
    session_id: str
    turn_id: str | None = None
    turn_revision: int | None = Field(default=None, ge=1)


class EarlySpeechCandidate(AgentContract):
    """A response-layer suggestion, never a committed task or final answer."""

    kind: Literal["none", "acknowledgment", "answer_prefix", "progress"]
    text: str | None = Field(default=None, max_length=200)
    basis: Literal[
        "none", "heard_request", "model_knowledge", "verified_result", "task_state"
    ] = "none"
    source_task_ids: list[str] = Field(default_factory=list, max_length=8)


class EarlyResponseContext(AgentContract):
    session_id: str
    draft_id: str
    chunk_id: str
    turn_revision: int = Field(ge=0)
    audio_boundary_ms: int = Field(ge=0)
    objective: str | None = Field(default=None, max_length=240)
    heard_fragment: str | None = Field(default=None, max_length=240)
    conversation_context: dict = Field(default_factory=dict)
    current_tasks: list[dict] = Field(default_factory=list, max_length=6)
    verified_results: list[dict] = Field(default_factory=list, max_length=6)
    route_decisions: list[dict] = Field(default_factory=list, max_length=8)
    handoff: dict | None = None
    configuration: dict = Field(default_factory=dict)
