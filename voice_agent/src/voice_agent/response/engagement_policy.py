"""Deterministic policy; inference is never invoked for every audio revision."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class EngagementInput:
    speech_active: bool
    silence_seconds: float
    turn_lifecycle: str
    turn_revision: int
    last_engagement_at: float | None = None
    now: float = 0
    response_status: str | None = None
    response_epoch: int = 0
    assistant_output_active: bool = False
    model_available: bool = False
    incomplete: bool = True


class EngagementPolicy:
    def __init__(self, enabled=False, minimum_pause_seconds=1.5, cooldown_seconds=12):
        if minimum_pause_seconds < 0.5 or cooldown_seconds < minimum_pause_seconds:
            raise ValueError("Engagement pause and cooldown are invalid.")
        self.enabled = enabled
        self.minimum_pause_seconds = minimum_pause_seconds
        self.cooldown_seconds = cooldown_seconds

    def decide(
        self, state: EngagementInput
    ) -> Literal["WAIT", "CONTINUE_LISTENING", "GENERATE_BRIEF_ACKNOWLEDGMENT"]:
        if state.speech_active or state.assistant_output_active:
            return "CONTINUE_LISTENING"
        if state.turn_lifecycle in {"aborted", "closed", "committed"}:
            return "WAIT"
        if not self.enabled or not state.model_available or not state.incomplete:
            return "WAIT"
        if state.response_status in {"GENERATING", "GENERATED"}:
            return "WAIT"
        if state.silence_seconds < self.minimum_pause_seconds:
            return "CONTINUE_LISTENING"
        if (
            state.last_engagement_at is not None
            and state.now - state.last_engagement_at < self.cooldown_seconds
        ):
            return "WAIT"
        return "GENERATE_BRIEF_ACKNOWLEDGMENT"
