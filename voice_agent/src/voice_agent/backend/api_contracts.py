"""Transport-specific request contracts; core semantic contracts remain shared."""

from typing import Literal

from pydantic import Field, StrictBool
from voice_agent.contracts import Contract, Input, Settings


class SettingsPatch(Settings):
    # Callers must explicitly supply the configuration version they edited.
    version: int = Field(ge=1)


class PlaygroundInput(Input):
    context_provider: Literal["empty", "fixture"] = "empty"
    fixture_id: Literal["travel"] = "travel"
    temperature: float | None = Field(default=None, ge=0, le=1)
    max_tokens: int | None = Field(default=None, ge=256, le=4096)


class ReplayRequest(Contract):
    trace_id: str = Field(min_length=1, max_length=80)
    mode: Literal["playback", "rerun"] = "playback"


class VoiceSessionOptions(Contract):
    """Per-call behavior and recording consent are independent options."""

    progressive_replies: StrictBool | None = None
    retain_call: StrictBool = False
    archive_call: StrictBool = False
    speak_replies: StrictBool = False
    snapshot_input_mode: Literal["delta", "cumulative"] | None = None
