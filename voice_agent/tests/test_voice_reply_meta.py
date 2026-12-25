import pytest
from voice_agent.response.coordinator import _safe_voice_reply


@pytest.mark.parametrize(
    "text",
    [
        "I understand that you're asking me to process and understand the spoken input you provide.",
        "You want me to analyze your audio input.",
        "My role is to interpret the spoken input.",
    ],
)
def test_voice_meta_is_replaced_without_answer_guessing(text):
    reply, replaced = _safe_voice_reply(
        text, {"input_mode": "audio"}, "GENERAL_CONVERSATION"
    )
    assert replaced
    assert reply == "I didn’t catch the question. Could you say it again?"


@pytest.mark.parametrize(
    "text, mode, kind",
    [
        (
            "A speech recognizer processes spoken input into text.",
            "audio",
            "GENERAL_CONVERSATION",
        ),
        (
            "You’re asking how models understand spoken input.",
            "audio",
            "GENERAL_CONVERSATION",
        ),
        ("You want me to analyze your audio input.", "text", "GENERAL_CONVERSATION"),
        ("You want me to analyze your audio input.", "audio", "GROUNDED_ANSWER"),
    ],
)
def test_meta_guard_respects_topic_and_route(text, mode, kind):
    assert _safe_voice_reply(text, {"input_mode": mode}, kind) == (text, False)
