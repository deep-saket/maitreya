from types import SimpleNamespace

import pytest
from voice_agent.orchestration.selector import CapabilitySelector


@pytest.mark.parametrize(
    "text,prior,ambiguities,route",
    [
        (
            "What is that answer multiplied by three?",
            "Two plus two equals four.",
            [],
            "GENERAL_CONVERSATION",
        ),
        (
            "Can you give a practical example of it?",
            "LoRA adapts a model.",
            [],
            "GENERAL_CONVERSATION",
        ),
        ("What is its latency?", None, [], "NEEDS_CLARIFICATION"),
        (
            "What is its latency?",
            "Moshi and Qwen were both mentioned.",
            ["Which model?"],
            "NEEDS_CLARIFICATION",
        ),
    ],
)
def test_pronouns_only_force_clarification_when_context_does_not_resolve(
    text, prior, ambiguities, route
):
    selector = CapabilitySelector(SimpleNamespace(plugins={}))
    context = {"messages": [{"role": "assistant", "content": prior}] if prior else []}
    (decision,) = selector.select(
        {"objectives": [text], "ambiguities": ambiguities}, "", context
    )
    assert decision.route == route
