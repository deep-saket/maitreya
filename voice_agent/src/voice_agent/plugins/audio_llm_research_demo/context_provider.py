"""Bounded task-aware context supplied through the generic context contract."""

from voice_agent.plugins.base import CapabilityContext

from .question_matcher import SOURCE_NAMES


def build_context(repository, definitions, enabled=True):
    catalogue = repository.catalogue()
    return CapabilityContext(
        plugin_id="audio_llm_research_demo",
        enabled=enabled,
        catalogue_id=catalogue.catalogue_id,
        catalogue_version=catalogue.catalogue_version,
        scope=catalogue.scope,
        review_status=catalogue.review_status,
        capabilities=definitions,
        topics=sorted(
            {
                key.split(".")[0]
                for key, entry in catalogue.entries.items()
                if entry.enabled
            }
        )[:100],
        supported_names=[
            names[0]
            for source, names in SOURCE_NAMES.items()
            if source in catalogue.sources
        ],
        canonical_questions={
            key: entry.question
            for key, entry in list(catalogue.entries.items())[:100]
            if entry.enabled and enabled
        },
        boundaries=[
            "Finite supplied catalogue only; no live web research.",
            "Only read-only answer and paper retrieval.",
            "Predicted keys are advisory; the plugin validates the current request.",
            "Source review metadata describes the supplied seed, not independent verification.",
        ],
    )
