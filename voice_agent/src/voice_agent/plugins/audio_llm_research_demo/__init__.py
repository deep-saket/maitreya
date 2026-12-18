"""Replaceable finite research domain. No model inference or network access."""

from .capability_definitions import capabilities
from .catalogue_importer import CatalogueError
from .context_provider import build_context
from .handlers import retrieve_paper, retrieve_qa
from .knowledge_repository import KnowledgeRepository
from .question_matcher import MatchingThresholds, QuestionMatcher


class DemoPlugin:
    plugin_id = "audio_llm_research_demo"

    def __init__(
        self,
        repository: KnowledgeRepository,
        enabled=True,
        thresholds: MatchingThresholds | None = None,
    ):
        self.repository = repository
        self.enabled = enabled
        self._disabled_capabilities: set[str] = set()
        self.matcher = QuestionMatcher(thresholds)

    def describe(self):
        return [
            definition.model_copy(
                update={
                    "enabled": self.enabled
                    and definition.capability_id not in self._disabled_capabilities
                }
            )
            for definition in capabilities(self.enabled)
        ]

    def set_capability_enabled(self, capability_id: str, enabled: bool):
        if capability_id not in {item.capability_id for item in self.describe()}:
            raise CatalogueError("Unknown capability")
        if enabled:
            self._disabled_capabilities.discard(capability_id)
        else:
            self._disabled_capabilities.add(capability_id)

    def context(self):
        return build_context(self.repository, self.describe(), self.enabled)

    def match(self, text, semantic=None, catalogue_version=None):
        result = self.matcher.match(
            text,
            self.repository.catalogue(catalogue_version),
            semantic,
            enabled=self.enabled,
        )
        if result.capability_id in self._disabled_capabilities:
            return result.model_copy(
                update={
                    "outcome": "UNSUPPORTED_CAPABILITY",
                    "accepted_key": None,
                    "capability_id": None,
                    "parameters": {},
                    "decision_reason": "CAPABILITY_DISABLED",
                }
            )
        return result

    def execute(self, capability_id, parameters, catalogue_version=None):
        if not self.enabled or capability_id in self._disabled_capabilities:
            raise CatalogueError("Research capability is disabled")
        handlers = {
            "research.qa.retrieve": retrieve_qa,
            "research.paper.retrieve": retrieve_paper,
        }
        if capability_id not in handlers:
            raise CatalogueError("Unknown research capability")
        return handlers[capability_id](self.repository, parameters, catalogue_version)


__all__ = ["DemoPlugin", "KnowledgeRepository", "MatchingThresholds"]
