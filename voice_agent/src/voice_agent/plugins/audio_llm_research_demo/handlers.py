"""Read-only handlers validate parameters and return stored evidence only."""

from pydantic import Field

from voice_agent.plugins.base import PluginContract, VerifiedResult

from .catalogue_importer import CatalogueError
from .knowledge_repository import KnowledgeRepository


class QAParameters(PluginContract):
    knowledge_key: str = Field(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
    include_aliases: bool = True


class PaperParameters(PluginContract):
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    include_questions: bool = True


def retrieve_qa(
    repository: KnowledgeRepository, parameters: dict, version=None
) -> VerifiedResult:
    values = QAParameters.model_validate(parameters)
    entry = repository.entry(values.knowledge_key, version)
    if not entry["enabled"]:
        raise CatalogueError("Knowledge entry is disabled")
    return VerifiedResult(
        capability_id="research.qa.retrieve",
        plugin_id="audio_llm_research_demo",
        catalogue_version=entry["catalogue_version"],
        knowledge_key=values.knowledge_key,
        canonical_question=entry["question"],
        answer=entry["answer"],
        aliases=entry["aliases"] if values.include_aliases else [],
        evidence_refs=entry["evidence_refs"],
        source_review_status=entry["review_status"],
        experimental=entry["experimental"] or entry["provenance"]["experimental"],
        payload={"provenance": entry["provenance"]},
    )


def retrieve_paper(
    repository: KnowledgeRepository, parameters: dict, version=None
) -> VerifiedResult:
    values = PaperParameters.model_validate(parameters)
    source = repository.source(values.source_id, version)
    catalogue = repository.catalogue(source["catalogue_version"])
    payload = dict(source)
    if values.include_questions:
        payload["questions"] = [
            {
                "knowledge_key": key,
                "question": catalogue.entries[key].question,
                "enabled": catalogue.entries[key].enabled,
            }
            for key in source["knowledge_keys"]
        ]
    else:
        payload.pop("knowledge_keys")
    return VerifiedResult(
        capability_id="research.paper.retrieve",
        plugin_id="audio_llm_research_demo",
        catalogue_version=catalogue.catalogue_version,
        answer=f"{source['title']} ({source['first_preprint_year']}): {source['url']}",
        source_review_status=catalogue.review_status,
        experimental=repository.metadata(catalogue.catalogue_version)["experimental"],
        payload=payload,
    )
