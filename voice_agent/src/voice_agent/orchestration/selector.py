"""Generic routing delegates all domain question matching to injected plugins."""

import re

from .schemas import ObjectiveDecision

_QUESTION_START = re.compile(r"^(?:how|what|which|where|when|why|who)\b", re.IGNORECASE)
_QUESTION_AUXILIARY = re.compile(
    r"\b(?:is|are|was|were|do|does|did|can|could|has|have|will|would|should)\b",
    re.IGNORECASE,
)
_QUESTION_BOUNDARY = re.compile(
    r"(?:[?;]\s*(?:and\s+)?|\s+and\s+)(?=(?:how|what|which|where|when|why|who)\b)",
    re.IGNORECASE,
)


def _separate_explicit_questions(text):
    """Recover independent questions the audio model combined into one string.

    Never use this rule to split lists or imperatives, to invent dependencies,
    or to restore a retracted intent. Module 2 validates each resulting clause.
    """
    if not _QUESTION_START.match(text.strip()):
        return [text]
    pieces = [part.strip() for part in _QUESTION_BOUNDARY.split(text)]
    if len(pieces) < 2 or not all(
        _QUESTION_START.match(part)
        and _QUESTION_AUXILIARY.search(" ".join(part.split()[:10]))
        for part in pieces
    ):
        return [text]
    return pieces


class CapabilitySelector:
    def __init__(self, registry):
        self.registry = registry

    def select(self, semantic, input_text, context):
        objectives = semantic.get("objectives") or [
            input_text or semantic.get("intent", "")
        ]
        if isinstance(objectives, str):
            objectives = [objectives]
        if len(objectives) == 1 and isinstance(objectives[0], str):
            objectives = _separate_explicit_questions(input_text or objectives[0])
        decisions = []
        for index, raw in enumerate(objectives[:12]):
            text = (
                raw.get("text", raw.get("objective", ""))
                if isinstance(raw, dict)
                else str(raw)
            )
            # The final semantic revision owns corrections; no provisional objective is reused.
            if not text.strip():
                text = input_text
            if len(objectives) == 1 and input_text:
                text = input_text
            resolved = self._resolve(text, context)
            objective_id = (
                raw.get("objective_id", f"objective-{index + 1}")
                if isinstance(raw, dict)
                else f"objective-{index + 1}"
            )
            decision = ObjectiveDecision(
                objective_id=objective_id,
                text=text,
                route="GENERAL_CONVERSATION",
                dependency_ids=list(raw.get("dependency_ids", []))
                if isinstance(raw, dict)
                else [],
                reason="ordinary_conversation",
            )
            lower = resolved.casefold()
            action = bool(
                re.search(
                    r"\b(book|purchase|buy|send|delete|transfer|schedule|reserve|pay|order|cancel)\b",
                    lower,
                )
            )
            if action:
                decision.route, decision.reason = (
                    "UNSUPPORTED_ACTION",
                    "no_registered_action_handler",
                )
                decisions.append(decision)
                continue
            matches = []
            domain_relevant = False
            for plugin in self.registry.plugins.values():
                domain = plugin.context()
                if not plugin.enabled:
                    if any(
                        re.search(r"\b" + re.escape(name.casefold()) + r"\b", lower)
                        for name in domain.supported_names
                    ):
                        decision.route, decision.reason = (
                            "UNSUPPORTED_ACTION",
                            "domain_plugin_disabled",
                        )
                    continue
                relevance = semantic.get("domain_relevance", {})
                semantic_domain = (
                    relevance in ("IN_DOMAIN", "POTENTIALLY_IN_DOMAIN")
                    if isinstance(relevance, str)
                    else (
                        isinstance(relevance, dict)
                        and bool(relevance.get(plugin.plugin_id))
                    )
                    or (isinstance(relevance, list) and plugin.plugin_id in relevance)
                )
                domain_relevant = (
                    domain_relevant
                    or semantic_domain
                    or any(
                        re.search(r"\b" + re.escape(term.casefold()) + r"\b", lower)
                        for term in domain.supported_names + domain.topics
                        if term
                    )
                )
                matched = plugin.match(
                    resolved,
                    semantic=semantic,
                    catalogue_version=domain.catalogue_version,
                )
                if matched.accepted_key and matched.capability_id:
                    definition = self.registry.definition(
                        matched.capability_id, plugin.plugin_id
                    )
                    if (
                        definition
                        and definition.execution_type == "READ_ONLY"
                        and not definition.requires_approval
                    ):
                        matches.append((plugin, matched, definition))
                elif matched.outcome == "AMBIGUOUS_MATCH":
                    decision.route, decision.reason, decision.match = (
                        "NEEDS_CLARIFICATION",
                        matched.decision_reason,
                        matched.model_dump(),
                    )
                elif (
                    matched.decision_reason.startswith("in_domain")
                    or "domain" in matched.decision_reason
                    and "out_of" not in matched.decision_reason
                ):
                    domain_relevant = True
            if len(matches) == 1:
                plugin, match, definition = matches[0]
                decision = decision.model_copy(
                    update={
                        "route": "SUPPORTED_TASK",
                        "plugin_id": plugin.plugin_id,
                        "capability_id": definition.capability_id,
                        "capability_version": definition.capability_version,
                        "parameters": match.parameters,
                        "match": match.model_dump(),
                        "reason": match.decision_reason,
                    }
                )
            elif len(matches) > 1:
                decision.route, decision.reason = (
                    "NEEDS_CLARIFICATION",
                    "multiple_registered_capabilities_match",
                )
            elif decision.route not in ("NEEDS_CLARIFICATION", "UNSUPPORTED_ACTION"):
                unresolved = (
                    bool(re.search(r"\b(that|it|its|this)\b", lower))
                    and resolved == text
                    and not context.get("messages")
                )
                # A determiner alone is not evidence of missing context. The
                # general writer has the conversation; it can resolve ordinary
                # follow-ups or ask if the referent really is ambiguous.
                if semantic.get("ambiguities") or unresolved:
                    decision.route, decision.reason = (
                        "NEEDS_CLARIFICATION",
                        "unresolved_reference",
                    )
                elif domain_relevant:
                    decision.route, decision.reason = (
                        "IN_DOMAIN_NO_MATCH",
                        "no_reliable_domain_match",
                    )
                elif semantic.get("intent", "").casefold() in {
                    "unsupported_action",
                    "action_request",
                }:
                    decision.route, decision.reason = (
                        "UNSUPPORTED_ACTION",
                        "unavailable_capability",
                    )
            decisions.append(decision)
        return decisions

    def _resolve(self, text, context):
        if not re.search(r"\b(it|its|that|this)\b", text.casefold()) and not re.search(
            r"\bwhat latency\b", text.casefold()
        ):
            return text
        keys = context.get("recent_knowledge_keys", [])
        # Generic reference resolution uses only a bounded, actually published topic.
        if keys:
            topic = keys[0].split(".", 1)[0]
            return (
                re.sub(r"\b(it|its|that|this)\b", topic, text, flags=re.IGNORECASE)
                + " "
                + topic
            )
        return text
