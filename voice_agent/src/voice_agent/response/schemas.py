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
