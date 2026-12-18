"""Bounded deterministic lexical matching; scores are uncalibrated similarities."""

import re
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel

from voice_agent.plugins.base import MatchCandidate, MatchResult

from .catalogue_importer import Catalogue, normalize

SOURCE_NAMES = {
    "salmonn": ["salmonn"],
    "qwen2_audio": ["qwen2 audio", "qwen 2 audio", "qwen two audio", "qwen to audio"],
    "moshi": ["moshi"],
    "qwen25_omni": ["qwen2 5 omni", "qwen 2 5 omni", "qwen25 omni"],
    "kimi_audio": ["kimi audio", "kimi"],
    "qwen3_omni": ["qwen3 omni", "qwen 3 omni"],
    "af3": ["audio flamingo 3", "af3", "af 3"],
    "af_next": ["audio flamingo next", "af next"],
    "minicpm_o45": ["minicpm o 4 5", "minicpm o45", "minicpm 4 5"],
    "mmau": ["mmau"],
    "audiobench": ["audiobench", "audio bench"],
}
STOP = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "was",
    "were",
    "be",
    "being",
    "do",
    "does",
    "did",
    "can",
    "could",
    "would",
    "should",
    "how",
    "what",
    "which",
    "who",
    "why",
    "when",
    "where",
    "in",
    "on",
    "at",
    "of",
    "to",
    "for",
    "from",
    "with",
    "by",
    "and",
    "or",
    "it",
    "its",
    "s",
    "this",
    "that",
    "there",
    "about",
    "tell",
    "me",
    "explain",
    "describe",
    "described",
    "report",
    "reported",
    "original",
    "paper",
    "according",
    "please",
    "main",
    "support",
    "use",
    "uses",
    "using",
    "have",
    "has",
    "many",
    "much",
}
SYNONYMS = {
    "lag": "latency",
    "delay": "latency",
    "fast": "latency",
    "speed": "latency",
    "architecture": "architecture",
    "architectural": "architecture",
    "combine": "architecture",
    "combines": "architecture",
    "process": "process",
    "processing": "process",
    "interaction": "interact",
    "interacts": "interact",
    "modes": "mode",
    "simultaneously": "duplex",
    "together": "duplex",
    "overlapping": "duplex",
    "listen": "duplex",
    "listening": "duplex",
    "speak": "duplex",
    "speaking": "duplex",
    "stream": "streaming",
    "streams": "streaming",
    "encoders": "encoder",
    "tokens": "token",
    "tokenization": "tokenizer",
    "tokenisation": "tokenizer",
    "seconds": "second",
    "hours": "hour",
    "inputs": "input",
    "outputs": "output",
    "responses": "response",
    "respond": "response",
    "responds": "response",
    "categories": "category",
    "aspects": "category",
    "tasks": "task",
    "datasets": "dataset",
    "clips": "clip",
    "examples": "example",
    "large": "size",
    "training": "pretraining",
    "trained": "pretraining",
    "data": "data",
    "long": "duration",
    "maximum": "duration",
    "length": "duration",
    "minutes": "duration",
    "types": "domain",
    "kinds": "domain",
    "domains": "domain",
    "modalities": "domain",
    "understands": "understand",
    "comprehend": "understand",
    "comprehension": "understand",
    "measured": "evaluate",
    "evaluates": "evaluate",
    "evaluating": "evaluate",
}


@dataclass(frozen=True)
class MatchingThresholds:
    acceptance: float = 0.53
    ambiguity_margin: float = 0.08
    minimum_topic_overlap: int = 1
    shortlist_size: int = 5


def semantic_mapping(value: dict | BaseModel | None) -> dict:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value or {}


def corrected_query(text: str) -> str:
    # A correction narrows the objective to the latest explicitly supplied wording.
    pieces = re.split(
        r"\b(?:actually|i mean|i meant|rather|instead|sorry|no[, ]+(?:i )?(?:mean|meant))\b",
        text,
        flags=re.IGNORECASE,
    )
    return (
        pieces[-1].strip() if len(pieces) > 1 and pieces[-1].strip() else text.strip()
    )


def source_ids(text: str, catalogue: Catalogue) -> set[str]:
    normalized = " " + normalize(text) + " "
    return {
        source
        for source in catalogue.sources
        if any(
            " " + alias + " " in normalized
            for alias in SOURCE_NAMES.get(source, [source.replace("_", " ")])
        )
    }


def tokens(text: str, sources: set[str]) -> set[str]:
    normalized = " " + normalize(text) + " "
    for source in sources:
        for alias in sorted(
            SOURCE_NAMES.get(source, [source.replace("_", " ")]), key=len, reverse=True
        ):
            normalized = normalized.replace(" " + alias + " ", " ")
    return {SYNONYMS.get(word, word) for word in normalized.split() if word not in STOP}


def is_unsupported(text: str) -> bool:
    return bool(
        re.search(
            r"\b(?:send|email|book|schedule|remind|download|install|deploy|delete|purchase|buy|train|finetune|fine tune|execute|run code|write code|implement|translate|compare|ranking|recommend)\b",
            normalize(text),
        )
    )


class QuestionMatcher:
    def __init__(self, thresholds: MatchingThresholds | None = None):
        self.thresholds = thresholds or MatchingThresholds()

    def match(
        self,
        text: str,
        catalogue: Catalogue,
        semantic: dict | BaseModel | None = None,
        enabled=True,
    ) -> MatchResult:
        started = perf_counter()
        objective = corrected_query(text)
        normalized = normalize(objective)
        # Voice understanding often wraps a question in a retrieval instruction.
        # The wrapper is not evidence that the user is asking for the paper itself.
        fact_wrapper = re.match(
            r"^(?:(?:please )?(?:retrieve|find|get|provide) (?:me )?(?:the )?)"
            r"(?:information|details|figures) (?:reported |given |described )?(?:in|by) ",
            normalized,
        )
        fact_query = normalized
        if fact_wrapper:
            fact_query = re.sub(
                r"\b(?:regarding|concerning)\b", "", normalized[fact_wrapper.end() :]
            )
        settings = {
            "acceptance": self.thresholds.acceptance,
            "ambiguity_margin": self.thresholds.ambiguity_margin,
            "minimum_topic_overlap": float(self.thresholds.minimum_topic_overlap),
        }
        hint = semantic_mapping(semantic)
        for field in (
            "knowledge_key",
            "question_key",
            "predicted_key",
            "candidate_question_key",
            "canonical_question_key",
        ):
            value = hint.get(field)
            if isinstance(value, str):
                predicted = value
                break
        else:
            predicted = None
        if (
            not predicted
            and isinstance(hint.get("candidate_keys"), list)
            and hint["candidate_keys"]
        ):
            predicted = hint["candidate_keys"][0]
        hint_rejection = None

        def result(
            outcome,
            method,
            reason,
            candidates=None,
            key=None,
            capability=None,
            parameters=None,
        ):
            candidates = (candidates or [])[: self.thresholds.shortlist_size]
            return MatchResult(
                outcome=outcome,
                normalized_query=normalized,
                accepted_key=key,
                capability_id=capability,
                parameters=parameters or {},
                candidates=candidates,
                rejected_candidates=[
                    c.knowledge_key for c in candidates if c.knowledge_key != key
                ],
                matching_method=method,
                decision_reason=reason,
                catalogue_version=catalogue.catalogue_version,
                thresholds=settings,
                latency_ms=(perf_counter() - started) * 1000,
                hint_rejection_reason=hint_rejection,
            )

        if not enabled:
            return result("UNSUPPORTED_CAPABILITY", "registry", "PLUGIN_DISABLED")
        if not normalized:
            return result("NO_MATCH", "lexical", "EMPTY_QUERY")
        if is_unsupported(objective):
            return result(
                "UNSUPPORTED_CAPABILITY",
                "operation_guard",
                "OPERATION_NOT_READ_ONLY_RETRIEVAL",
            )

        identities = source_ids(objective, catalogue)
        query_terms = tokens(fact_query, identities)
        # A request ending in "paper" can still ask for a fact from that paper.
        # Only interpret a bare lookup verb and document qualifiers as a paper request.
        lookup_terms = {
            "show",
            "retrieve",
            "find",
            "get",
            "research",
            "published",
            "preprint",
            "itself",
        }
        # Explicit paper lookup is distinct from answering questions about that paper.
        if not fact_wrapper and (
            re.search(
                r"\b(?:link|url|reference|citation|arxiv|source|paper title)\b",
                normalized,
            )
            or (
                query_terms <= lookup_terms
                and re.match(
                    r"^(?:please )?(?:show|retrieve|find|get)\b.*\bpaper(?: itself)?$",
                    normalized,
                )
            )
        ):
            if len(identities) == 1:
                source = next(iter(identities))
                return result(
                    "EXACT_MATCH",
                    "source_name",
                    "KNOWN_SOURCE_IDENTIFIER",
                    key=source,
                    capability="research.paper.retrieve",
                    parameters={"source_id": source, "include_questions": True},
                )
            if len(identities) > 1:
                return result(
                    "AMBIGUOUS_MATCH", "source_name", "MULTIPLE_SOURCE_REFERENCES"
                )

        if predicted:
            if predicted not in catalogue.entries:
                hint_rejection = "UNKNOWN_HINT_KEY"
            elif not catalogue.entries[predicted].enabled:
                hint_rejection = "DISABLED_HINT_KEY"

        candidates = []
        exact = None
        for key, entry in catalogue.entries.items():
            if not entry.enabled:
                continue
            entry_sources = {ref.source_id for ref in entry.evidence_refs}
            if identities and not identities.intersection(entry_sources):
                continue
            phrases = [
                (entry.question, "canonical"),
                *[(alias, "alias") for alias in entry.aliases],
            ]
            if normalized == normalize(key):
                exact = (key, "key", "EXACT_MATCH")
            best_score, best_terms = 0.0, []
            best_method = "lexical"
            for phrase, method in phrases:
                if normalized == normalize(phrase):
                    exact = (
                        key,
                        method,
                        "ALIAS_MATCH" if method == "alias" else "EXACT_MATCH",
                    )
                phrase_terms = tokens(phrase, entry_sources)
                shared = query_terms & phrase_terms
                query_coverage = len(shared) / max(1, len(query_terms))
                phrase_coverage = len(shared) / max(1, len(phrase_terms))
                score = 0.68 * query_coverage + 0.32 * phrase_coverage
                if identities:
                    score = 0.1 + 0.9 * score
                if not shared:
                    score = 0.1 if identities else 0.0
                if score > best_score:
                    best_score, best_terms, best_method = score, sorted(shared), method
            candidates.append(
                MatchCandidate(
                    knowledge_key=key,
                    canonical_question=entry.question,
                    score=round(best_score, 6),
                    method="lexical_" + best_method,
                    matched_terms=best_terms,
                    reason="Uncalibrated lexical overlap; not a correctness probability",
                )
            )
        candidates.sort(
            key=lambda candidate: (-candidate.score, candidate.knowledge_key)
        )
        if exact:
            key, method, outcome = exact
            if predicted and predicted != key:
                hint_rejection = hint_rejection or "HINT_INCONSISTENT_WITH_QUERY"
            candidates.sort(
                key=lambda candidate: (
                    candidate.knowledge_key != key,
                    -candidate.score,
                    candidate.knowledge_key,
                )
            )
            if candidates:
                candidates[0] = candidates[0].model_copy(
                    update={"score": 1.0, "method": method}
                )
            return result(
                outcome,
                method,
                "VALIDATED_EXACT_KEY" if method == "key" else "NORMALIZED_TEXT_MATCH",
                candidates,
                key,
                "research.qa.retrieve",
                {"knowledge_key": key},
            )
        if not candidates:
            return result("NO_MATCH", "lexical", "NO_ENABLED_CANDIDATES")
        top = candidates[0]
        if predicted and top.knowledge_key != predicted:
            hint_rejection = hint_rejection or "HINT_INCONSISTENT_WITH_QUERY"
        if (
            top.score < self.thresholds.acceptance
            or len(top.matched_terms) < self.thresholds.minimum_topic_overlap
        ):
            if identities and not query_terms and len(candidates) > 1:
                return result(
                    "AMBIGUOUS_MATCH", "lexical", "SOURCE_WITHOUT_OBJECTIVE", candidates
                )
            return result(
                "NO_MATCH", "lexical", "BELOW_ACCEPTANCE_THRESHOLD", candidates
            )
        if not identities and len(top.matched_terms) < 2:
            return result(
                "NO_MATCH", "lexical", "INSUFFICIENT_DOMAIN_REFERENCE", candidates
            )
        if (
            len(candidates) > 1
            and top.score - candidates[1].score < self.thresholds.ambiguity_margin
        ):
            return result(
                "AMBIGUOUS_MATCH", "lexical", "CANDIDATE_MARGIN_TOO_SMALL", candidates
            )
        if predicted and top.knowledge_key == predicted and not hint_rejection:
            method, reason = "validated_key_hint", "HINT_VALIDATED_AGAINST_QUERY"
        else:
            method, reason = "lexical", "LEXICAL_ACCEPTANCE_THRESHOLD"
        return result(
            "SEMANTIC_MATCH",
            method,
            reason,
            candidates,
            top.knowledge_key,
            "research.qa.retrieve",
            {"knowledge_key": top.knowledge_key},
        )
