"""Boundaries for speech suggested by an unfinished audio interpretation."""

NEUTRAL_LINES = frozenset({"sure.", "i see.", "i’m listening.", "i'm listening."})
CHECKING_LINE = "Let me check the source."

_WRAPPER = frozenset(
    {
        "understand the spoken user input",
        "microphone recording",
        "propose the task change from the spoken request in the audio",
        "decide whether this spoken request is complete, using the json format",
    }
)


def is_listener_instruction(value: str) -> bool:
    return " ".join(value.casefold().strip().rstrip(".!?:").split()) in _WRAPPER


def neutral_preliminary(line: str | None) -> bool:
    return bool(line and line.strip().casefold() in NEUTRAL_LINES)


def is_voice_fragment(value: str) -> bool:
    """Standalone continuations do not supply a separate conversational turn."""
    normalized = " ".join(value.casefold().strip().rstrip(".!?,…").split())
    return normalized in {"as well", "also", "and", "and then", "or", "but", "because"}
