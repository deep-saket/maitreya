"""Bounded public dialogue for hearing and early response context."""

from collections.abc import Mapping

from .storage import redact

_MAX_MESSAGES = 16
_MAX_CHARACTERS = 2000
_INTERRUPTED = "[Playback interrupted; no complete phrase was confirmed played.]"


def recent_dialogue(
    snapshot: Mapping[str, object],
    *,
    message_limit: int = 4,
    char_limit: int = 320,
) -> list[dict[str, str]]:
    """Copy recent user/assistant text without treating unheard speech as context.

    Limits are clamped to 16 messages and 2,000 characters per message. Zero or
    negative limits disable projection. The source snapshot remains unchanged.
    """
    message_limit = max(0, min(message_limit, _MAX_MESSAGES))
    char_limit = max(0, min(char_limit, _MAX_CHARACTERS))
    messages = snapshot.get("messages", [])
    if not message_limit or not char_limit or not isinstance(messages, (list, tuple)):
        return []
    recent: list[dict[str, str]] = []
    for message in reversed(messages):
        if not isinstance(message, Mapping):
            continue
        role = message.get("role")
        content = message.get("content")
        if (
            not isinstance(role, str)
            or role not in {"user", "assistant"}
            or not isinstance(content, str)
        ):
            continue
        playback = message.get("voice_playback")
        if (
            role == "assistant"
            and isinstance(playback, Mapping)
            and playback.get("playback_status") == "interrupted"
        ):
            rendered = playback.get("fully_rendered_text")
            content = (
                rendered
                if isinstance(rendered, str) and rendered.strip()
                else _INTERRUPTED
            )
        content = redact(content).strip()[:char_limit]
        if not content:
            continue
        recent.append({"role": role, "content": content})
        if len(recent) == message_limit:
            break
    return list(reversed(recent))
