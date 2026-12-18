"""Generic, validated Module 2 contracts. Domain data belongs in payloads."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


Route = Literal[
    "SUPPORTED_TASK",
    "GENERAL_CONVERSATION",
    "IN_DOMAIN_NO_MATCH",
    "NEEDS_CLARIFICATION",
    "UNSUPPORTED_ACTION",
]
TaskStatus = Literal[
    "PROPOSED",
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "BLOCKED",
    "PENDING_APPROVAL",
]


class ObjectiveDecision(AgentContract):
    objective_id: str
    text: str
    route: Route
    capability_id: str | None = None
    capability_version: str | None = None
    plugin_id: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    dependency_ids: list[str] = Field(default_factory=list)
    match: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class TaskRecord(AgentContract):
    task_id: str
    request_id: str
    session_id: str
    thread_id: str
    turn_id: str
    turn_revision: int = Field(ge=1)
    objective_id: str
    capability_id: str
    capability_version: str
    task_version: int = Field(default=1, ge=1)
    status: TaskStatus = "PENDING"
    input_payload: dict[str, Any]
    dependency_ids: list[str] = Field(default_factory=list)
    idempotency_key: str
    attempt_count: int = 0
    created_at: str
    updated_at: str
    error_metadata: dict | None = None


class TaskResult(AgentContract):
    result_id: str
    task_id: str
    status: Literal["COMPLETED", "FAILED"]
    result_payload: dict[str, Any]
    evidence_refs: list[Any] = Field(default_factory=list)
    handler_version: str
    catalogue_version: str | None = None
    execution_timestamp: str
    validation_status: Literal["VALIDATED", "REJECTED"]
    error_metadata: dict | None = None


class UnderstandingEvent(AgentContract):
    event_id: str
    event_type: Literal[
        "PROVISIONAL_UNDERSTANDING_UPDATED",
        "TURN_COMMITTED",
        "END_CANDIDATE_INVALIDATED",
        "TURN_ABORTED",
        "INTERRUPTION",
    ]
    session_id: str
    turn_id: str
    turn_revision: int = Field(ge=1)
    request_id: str
    semantic: dict[str, Any] = Field(default_factory=dict)
    input_text: str = Field(default="", max_length=16000)
    trace_id: str | None = None
