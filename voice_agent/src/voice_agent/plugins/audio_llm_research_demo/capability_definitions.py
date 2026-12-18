"""The two finite, read-only demonstration capabilities."""

from voice_agent.plugins.base import CapabilityDefinition, VerifiedResult

from .handlers import PaperParameters, QAParameters


def capabilities(enabled=True) -> list[CapabilityDefinition]:
    return [
        CapabilityDefinition(
            capability_id=identifier,
            display_name=name,
            description=description,
            plugin_id="audio_llm_research_demo",
            enabled=enabled,
            supported_domains=["audio_llm_research"],
            supported_operations=[operation],
            input_schema=parameters.model_json_schema(),
            output_schema=VerifiedResult.model_json_schema(),
            handler_identifier=handler,
            documentation_reference="docs/research-demo-plugin.md",
        )
        for identifier, name, description, operation, parameters, handler in [
            (
                "research.qa.retrieve",
                "Retrieve research answer",
                "Retrieve a finite catalogue answer and its supplied evidence references.",
                "question_answering",
                QAParameters,
                "audio_llm_research_demo.handlers.retrieve_qa",
            ),
            (
                "research.paper.retrieve",
                "Retrieve research paper",
                "Retrieve supplied paper metadata and associated catalogue questions.",
                "paper_retrieval",
                PaperParameters,
                "audio_llm_research_demo.handlers.retrieve_paper",
            ),
        ]
    ]
