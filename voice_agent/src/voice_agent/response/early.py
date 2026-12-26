"""Bounded response proposals from chunk meaning and actual session/task state."""

import asyncio
import json
import re
import time

from pydantic import ValidationError

from voice_agent.storage import redact

from .schemas import EarlyResponseContext, EarlySpeechCandidate

EARLY_RESPONSE_TIMEOUT = 2.0
RESEARCH_PROGRESS_CAPABILITIES = frozenset(
    {"research.qa.retrieve", "research.paper.retrieve"}
)
_ACKS = frozenset(
    {
        "sure.",
        "i see.",
        "i'm listening.",
        "i’m listening.",
        "i'm following.",
        "i’m following.",
        "okay.",
        "got it.",
        "all right.",
    }
)
_WORK = re.compile(
    r"\b(?:check(?:ing)?|fetch(?:ing)?|search(?:ing)?|look(?:ing)? up|found|retriev\w*)\b",
    re.IGNORECASE,
)
_ACTION = re.compile(
    r"\b(?:i (?:have |will |am |just )?|i've |i'm |let me )"
    r"(?:book|send|transfer|delete|purchase|execute|run)\b",
    re.IGNORECASE,
)


def committed_task_speech(store, turn):
    """Compose status speech only from this committed request's actual tasks."""
    rows = store.rows(
        """SELECT t.task_id,t.status,t.payload,r.payload AS result
           FROM task_records t LEFT JOIN task_results r ON t.task_id=r.task_id
           WHERE t.session_id=? AND t.request_id=? ORDER BY t.rowid""",
        (turn["session_id"], turn["request_id"]),
    )
    for row in rows:
        task = json.loads(row["payload"])
        if task.get("capability_id") not in RESEARCH_PROGRESS_CAPABILITIES:
            continue
        if (
            row["status"] == "COMPLETED"
            and row["result"]
            and json.loads(row["result"]).get("validation_status") == "VALIDATED"
        ):
            yield (
                row["task_id"],
                "completed",
                "I found a result. Let me put it together.",
            )
        elif row["status"] == "RUNNING":
            yield row["task_id"], "started", "I’m checking the source."


def handoff_speech(event_type, details):
    """A status sentence cannot promise work that has not actually started."""
    if not details or not details.get("handoff_id"):
        return None
    if event_type == "VOICE_HANDOFF_READY":
        return details["handoff_id"], "result", "I found a possible match."
    if event_type == "VOICE_HANDOFF_STARTED":
        return details["handoff_id"], "started", "I’m checking a source."
    return None


class EarlyResponsePlanner:
    def __init__(self, repository, gateway, prompts, context_provider, get_settings):
        self.repository = repository
        self.gateway = gateway
        self.prompts = prompts
        self.context_provider = context_provider
        self.get_settings = get_settings

    def snapshot(
        self,
        session_id,
        *,
        draft_id,
        revision,
        chunk_id,
        audio_boundary_ms,
        objective,
        heard_fragment,
        route_decisions,
        handoff=None,
        configuration=None,
    ) -> EarlyResponseContext:
        tasks, results = [], []
        for task in self.repository.list(session_id=session_id)[:6]:
            tasks.append(
                {
                    "task_id": task.task_id,
                    "request_id": task.request_id,
                    "status": task.status,
                    "capability_id": task.capability_id,
                }
            )
            result = self.repository.result(task.task_id)
            if (
                result
                and result.status == "COMPLETED"
                and result.validation_status == "VALIDATED"
            ):
                payload = result.result_payload
                results.append(
                    {
                        "task_id": task.task_id,
                        "answer": str(payload.get("answer", ""))[:1200],
                        "evidence_refs": result.evidence_refs[:4],
                    }
                )
        conversation = self.context_provider(session_id)
        conversation = {
            "messages": [
                {"role": item["role"], "content": str(item["content"])[:480]}
                for item in conversation.get("messages", [])[-4:]
            ]
        }
        if handoff:
            output = handoff.get("output") or {}
            handoff = {
                key: handoff[key]
                for key in ("handoff_id", "capability_id", "status")
                if key in handoff
            } | {
                "output": {
                    "verified": output.get("verified"),
                    "answer": str(output.get("answer") or "")[:1200],
                    "evidence_refs": [
                        str(ref)[:240] for ref in output.get("evidence_refs", [])[:4]
                    ],
                }
            }
        return EarlyResponseContext(
            session_id=session_id,
            draft_id=draft_id,
            chunk_id=chunk_id,
            turn_revision=revision,
            audio_boundary_ms=audio_boundary_ms,
            objective=objective,
            heard_fragment=heard_fragment,
            conversation_context=redact(conversation),
            current_tasks=tasks,
            verified_results=redact(results),
            route_decisions=redact(
                [
                    {
                        key: item[key]
                        for key in ("objective_id", "text", "route", "capability_id")
                        if key in item
                    }
                    for item in route_decisions[:8]
                ]
            ),
            handoff=redact(handoff),
            configuration=configuration or dict(self.get_settings()),
        )

    @staticmethod
    def rejection(
        candidate: EarlySpeechCandidate, context: EarlyResponseContext
    ) -> str | None:
        text = " ".join((candidate.text or "").split())
        routes = {item.get("route") for item in context.route_decisions}
        if candidate.kind == "none":
            return "no useful early speech proposed"
        if not text or _ACTION.search(text):
            return "empty speech or unsupported action claim"
        if re.search(
            r"\[[^\]]*\b(?:not provided|unknown|missing|placeholder)\b[^\]]*\]",
            text,
            re.IGNORECASE,
        ):
            return "speech contains an unresolved placeholder"
        if candidate.source_task_ids:
            return "no committed task is a source for this provisional draft"
        if candidate.kind == "acknowledgment":
            return (
                None
                if text.casefold() in _ACKS and candidate.basis == "heard_request"
                else "acknowledgment is not neutral"
            )
        if candidate.kind == "progress":
            handoff = context.handoff or {}
            if candidate.basis != "task_state" or handoff.get("status") not in {
                "running",
                "ready",
            }:
                return "no matching current lookup supports progress"
            allowed = {
                "i’m checking a source.",
                "i'm checking a source.",
                "let me check the source.",
            }
            if handoff.get("status") == "ready":
                allowed |= {
                    "i found a possible match.",
                    "i found a result. let me put it together.",
                }
            return (
                None
                if text.casefold() in allowed
                else "progress is not supported by the current work state"
            )
        if not context.objective or routes & {
            "NEEDS_CLARIFICATION",
            "UNSUPPORTED_ACTION",
            "IN_DOMAIN_NO_MATCH",
        }:
            return "request is incomplete, ambiguous or unsupported"
        if candidate.basis == "model_knowledge" and routes == {"GENERAL_CONVERSATION"}:
            return (
                "lookup claim has no corresponding work" if _WORK.search(text) else None
            )
        if candidate.basis == "verified_result":
            handoff = context.handoff or {}
            output = handoff.get("output") or {}
            if handoff.get("status") == "ready" and output.get("verified") is True:
                answer = str(output.get("answer", ""))
                if text and text in answer:
                    return None
            return "prefix is not an extract of the current verified result"
        return "speech basis does not support this response"

    async def propose(
        self, context: EarlyResponseContext, *, valid, emit, record_context=True
    ):
        identity = {
            "chunk_id": context.chunk_id,
            "draft_id": context.draft_id,
            "turn_revision": context.turn_revision,
            "audio_boundary_ms": context.audio_boundary_ms,
        }
        if record_context:
            emit(
                "VOICE_RESPONSE_CONTEXT",
                {**identity, "context_snapshot": context.model_dump()},
            )

        def decision(value, reason):
            emit(
                "VOICE_EARLY_SPEECH_DECISION",
                {**identity, "decision": value, "reason": reason},
            )

        if not valid():
            decision("cancelled", "chunk was superseded before response planning")
            return None
        if not (context.objective or context.heard_fragment):
            decision("none", "no usable chunk meaning yet")
            return None
        model_input = context.model_dump(
            exclude={
                "configuration",
                "session_id",
                "draft_id",
                "chunk_id",
                "turn_revision",
                "audio_boundary_ms",
            }
        )
        model_input["eligible_kinds"] = (
            ["acknowledgment", "none"]
            if not context.objective
            else ["answer_prefix", "acknowledgment", "progress", "none"]
        )
        prompt = self.prompts.compose("early_voice_response", context=model_input)
        cue = (
            "The objective is absent, so return only a neutral acknowledgment or none. "
            "For an acknowledgment choose I see., Sure., or I'm listening. "
            "Never repeat, complete or answer the heard fragment; never ask a question."
            if not context.objective
            else "Propose one eligible candidate for the objective using the supplied context. "
            "Return only the specified JSON object, with no role narration."
        )
        messages = [*prompt["messages"], {"role": "user", "content": cue}]
        cfg = dict(context.configuration or self.get_settings())
        cfg.update(
            max_tokens=256,
            timeout_seconds=min(float(cfg.get("timeout_seconds", 90)), 5),
        )
        started = time.monotonic()
        try:
            async with asyncio.timeout(EARLY_RESPONSE_TIMEOUT):
                generated = await self.gateway.text(
                    messages,
                    deployment_id=cfg.get("text_deployment_id"),
                    settings=cfg,
                )
            raw = generated["content"].strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            candidate = EarlySpeechCandidate.model_validate_json(raw)
            emit(
                "VOICE_EARLY_SPEECH_PROPOSED",
                {
                    **identity,
                    "speech_candidate": candidate.model_dump(),
                    "model_input": model_input,
                    "model_messages": messages,
                    "prompt": {
                        "prompt_id": "early_voice_response",
                        "version": prompt["version"],
                    },
                    "model": {
                        "deployment_id": (generated.get("model") or {}).get(
                            "deployment_id"
                        ),
                        **{
                            k: generated[k]
                            for k in ("model_identifier", "latency_ms")
                            if k in generated
                        },
                    },
                    "stage_duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
            if not valid():
                decision("cancelled", "chunk was superseded during response planning")
                return None
            reason = self.rejection(candidate, context)
            if reason:
                decision("none" if candidate.kind == "none" else "rejected", reason)
                return None
            decision(
                "accepted", "current response candidate passed its provenance checks"
            )
            return candidate
        except asyncio.CancelledError:
            decision(
                "cancelled",
                "response planning cancelled for newer input or final priority",
            )
            raise
        except TimeoutError:
            decision("rejected", "early response exceeded its two-second deadline")
        except ValidationError:
            decision("rejected", "early response failed its typed candidate contract")
        except (ValueError, KeyError, IndexError):
            decision("rejected", "early response was not a valid candidate JSON object")
        except Exception:  # noqa: BLE001 — optional model failure leaves final response independent
            decision("rejected", "early response model unavailable")
        return None
