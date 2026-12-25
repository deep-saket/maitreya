import pytest
from voice_agent.response.coordinator import _reply_prompt_messages

BASE = [{"role": "system", "content": "User-selected reply prompt"}]


def test_spoken_conversation_adds_loose_style_without_mutating_studio_prompt():
    output = _reply_prompt_messages(
        BASE, {"input_mode": "audio"}, "GENERAL_CONVERSATION"
    )
    instruction = output[0]["content"]
    assert instruction.startswith(BASE[0]["content"])
    assert "warm, curious colleague" in instruction
    assert "at most one" in instruction
    assert BASE == [{"role": "system", "content": "User-selected reply prompt"}]


@pytest.mark.parametrize(
    "input_mode, kind",
    [
        ("text", "GENERAL_CONVERSATION"),
        (None, "GENERAL_CONVERSATION"),
        ("audio", "GROUNDED_ANSWER"),
        ("audio", "PROVISIONAL_ENGAGEMENT"),
        ("audio", "ERROR"),
        ("audio", "CLARIFICATION"),
    ],
)
def test_typed_and_safety_sensitive_routes_keep_original_prompt(input_mode, kind):
    assert _reply_prompt_messages(BASE, {"input_mode": input_mode}, kind) == BASE
