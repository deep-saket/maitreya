"""Bounded, opt-in local work from a voice draft. Never writes tasks or replies."""

import asyncio
import json
import time

from voice_agent.plugins.base import VerifiedResult
from voice_agent.storage import uid

from .schemas import ObjectiveDecision


class VoiceHandoff:
    def __init__(self, registry, allowed=()):
        self.registry = registry
        self.allowed = frozenset(allowed)
        self.entries = {}

    def clear(self, session_id):
        self.entries.pop(session_id, None)

    def status(self, session_id, draft_id):
        item = self.entries.get(session_id)
        if item and item["draft_id"] == draft_id and item["until"] > time.monotonic():
            return {k: item[k] for k in ("handoff_id", "capability_id", "status")}
        return None

    def preview(self, session_id, draft_id, revision):
        """Read only the verified result belonging to this exact current draft."""
        status = self.status(session_id, draft_id)
        item = self.entries.get(session_id)
        if not status or not item or item["key"][0] != revision:
            return None
        return {**status, "output": item.get("output")}

    def key(self, revision, capability_id, capability_version, params):
        return (
            revision,
            self.registry.version,
            capability_id,
            capability_version,
            json.dumps(params, sort_keys=True),
        )

    async def prepare(self, session, draft, candidates, valid, report):
        revision = draft["revision"]
        old = self.entries.get(session)
        decisions = [
            ObjectiveDecision.model_validate(x)
            for x in candidates.get("candidates", [])
        ]
        choice = decisions[0] if len(decisions) == 1 else None
        definition = (
            self.registry.definition(choice.capability_id, choice.plugin_id)
            if choice and choice.route == "SUPPORTED_TASK"
            else None
        )
        if not valid():
            return None
        if (
            not definition
            or (definition.plugin_id, definition.capability_id) not in self.allowed
            or definition.requires_approval
            or definition.execution_type != "READ_ONLY"
            or definition.capability_version != choice.capability_version
            or not choice.match.get("catalogue_version")
        ):
            self.clear(session)
            if old:
                report(
                    "VOICE_HANDOFF_SUPERSEDED",
                    {
                        "handoff_id": old["handoff_id"],
                        "reason": "no eligible current objective",
                    },
                )
            return None
        params = {
            **choice.parameters,
            "catalogue_version": choice.match["catalogue_version"],
        }
        key = self.key(
            revision, choice.capability_id, choice.capability_version, params
        )
        if (
            old
            and self.status(session, draft["draft_id"])
            and (
                old["key"] == key
                or (
                    old["status"] == "ready"
                    and old["key"][1:] == key[1:]
                    and revision >= old["key"][0]
                )
            )
        ):
            old["key"] = key
            return self.status(session, draft["draft_id"])
        if old:
            report(
                "VOICE_HANDOFF_SUPERSEDED",
                {
                    "handoff_id": old["handoff_id"],
                    "reason": "new candidate inputs or revision",
                },
            )
        item = {
            "handoff_id": uid(),
            "draft_id": draft["draft_id"],
            "capability_id": choice.capability_id,
            "status": "running",
            "key": key,
            "until": time.monotonic() + 60,
        }
        self.entries[session] = item
        report("VOICE_HANDOFF_STARTED", self.status(session, draft["draft_id"]))
        version = params.pop("catalogue_version")
        plugin = self.registry.plugins[definition.plugin_id]
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(
                    plugin.execute,
                    definition.capability_id,
                    params,
                    catalogue_version=version,
                ),
                timeout=min(5.0, float(definition.timeout_policy.get("seconds", 5))),
            )
            value = VerifiedResult.model_validate(raw)
            if (
                not value.verified
                or value.plugin_id != definition.plugin_id
                or value.capability_id != definition.capability_id
                or value.catalogue_version != version
                or (
                    params.get("knowledge_key")
                    and value.knowledge_key != params["knowledge_key"]
                )
                or not (value.answer or value.payload)
            ):
                raise ValueError("Unverified or mismatched preliminary result")
        except asyncio.CancelledError:
            if self.entries.get(session) is item:
                self.clear(session)
            raise
        except Exception:  # noqa: BLE001 — worker boundary: committed path remains independent
            if valid() and self.entries.get(session) is item:
                item["status"] = "failed"
                report("VOICE_HANDOFF_FAILED", self.status(session, draft["draft_id"]))
            return None
        if not valid() or self.entries.get(session) is not item:
            if self.entries.get(session) is item:
                self.clear(session)
            return None
        item.update(status="ready", output=value.model_dump())
        report("VOICE_HANDOFF_READY", self.status(session, draft["draft_id"]))
        return self.status(session, draft["draft_id"])

    def take(self, request, task, definition):
        item = self.entries.get(task.session_id)
        if (
            not item
            or item["status"] != "ready"
            or request.get("call_draft_id") != item["draft_id"]
            or item["until"] <= time.monotonic()
            or request.get("boundary") != "automatic_turn"
            or request.get("input_mode") != "audio"
            or (definition.plugin_id, definition.capability_id) not in self.allowed
            or item["key"]
            != self.key(
                task.turn_revision,
                task.capability_id,
                task.capability_version,
                task.input_payload,
            )
        ):
            return None
        self.clear(task.session_id)
        return item["handoff_id"], item["output"]
