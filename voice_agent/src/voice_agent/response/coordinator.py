import asyncio
import inspect
import json
import time

from voice_agent.storage import now, redact, uid

from .context import SessionContextProvider
from .schemas import ResponseRecord
from .validator import engagement_text, grounded_text


class ResponseCoordinator:
    def __init__(self, repository, gateway, prompts, get_settings=None):
        self.repository = repository
        self.gateway = gateway
        self.prompts = prompts
        self.get_settings = get_settings or (dict)
        self.active = {}

    def settings(self):
        settings = self.get_settings()
        return settings.model_dump() if hasattr(settings, "model_dump") else settings

    def context(self, session_id, exclude_request_id=None):
        settings = self.settings()
        return SessionContextProvider(
            self.repository,
            settings.get("context_history_limit", 8),
            settings.get("context_char_budget", 10000),
        ).snapshot(session_id, exclude_request_id)

    def list(self, session_id=None, request_id=None):
        where, args = [], []
        for name, value in (("session_id", session_id), ("request_id", request_id)):
            if value is not None:
                where.append(name + "=?")
                args.append(value)
        query = (
            "SELECT payload FROM response_records"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY rowid DESC LIMIT 500"
        )
        return [
            ResponseRecord.model_validate_json(row[0])
            for row in self.repository.db.execute(query, args)
        ]

    def _save(self, response, publish=False):
        repo = self.repository
        with repo.guard(), repo.db:
            if publish and repo.epoch(response.session_id) != response.response_epoch:
                response = response.model_copy(
                    update={
                        "response_status": "CANCELLED",
                        "delivery_status": "CANCELLED_BEFORE_PUBLICATION",
                        "text_content": "",
                        "completed_at": now(),
                    }
                )
            repo.db.execute(
                "INSERT INTO response_records VALUES(?,?,?,?,?) ON CONFLICT(response_id) DO UPDATE SET payload=excluded.payload",
                (
                    response.response_id,
                    response.request_id,
                    response.session_id,
                    response.response_epoch,
                    response.model_dump_json(),
                ),
            )
            # Provisional engagement has no committed-turn FK and is live-only.
            if response.response_type != "PROVISIONAL_ENGAGEMENT" and publish:
                repo._event(
                    response.turn_id,
                    "RESPONSE_CANCELLED"
                    if response.response_status == "CANCELLED"
                    else "RESPONSE_COMPLETED",
                    {
                        "session_id": response.session_id,
                        "request_id": response.request_id,
                        "response": response.model_dump(),
                    },
                    "response:" + response.response_id,
                )
        return response

    async def generate(self, request, decisions, results, provisional=False):
        existing = self.list(request_id=request["request_id"])
        existing = next(
            (
                item
                for item in existing
                if item.response_epoch == request["response_epoch"]
            ),
            None,
        )
        if existing and existing.response_status != "GENERATING":
            return existing
        payloads = [
            item.result_payload
            for item in results
            if item.status == "COMPLETED" and item.validation_status == "VALIDATED"
        ]
        failed = [item for item in results if item.status != "COMPLETED"]
        routes = {item.route for item in decisions}
        if provisional:
            kind, profile = "PROVISIONAL_ENGAGEMENT", "provisional_engagement"
        elif payloads:
            kind, profile = "GROUNDED_ANSWER", "grounded_response"
        elif failed:
            kind, profile = "ERROR", "unsupported_request"
        elif "NEEDS_CLARIFICATION" in routes:
            kind, profile = "CLARIFICATION", "clarification"
        elif "IN_DOMAIN_NO_MATCH" in routes:
            kind, profile = "KNOWLEDGE_UNAVAILABLE", "unsupported_request"
        elif "UNSUPPORTED_ACTION" in routes:
            kind, profile = "UNSUPPORTED_REQUEST", "unsupported_request"
        else:
            kind, profile = "GENERAL_CONVERSATION", "general_conversation"
        context = self.context(request["session_id"], request["request_id"])
        context["capability_metadata"] = request.get("capability_context", {})
        context["route_decisions"] = [item.model_dump() for item in decisions]
        context["verified_results"] = payloads
        # Keep the full inspector snapshot. For ordinary replies, send history as
        # chat roles and leave routing schemas, catalogue, and IDs out of the model prompt.
        conversational = kind == "GENERAL_CONVERSATION"
        clarifying = kind == "CLARIFICATION"
        semantic = request.get("semantic", {})
        prompt_context = (
            {
                "current_ambiguities": semantic.get("ambiguities", [])[:5],
                "candidate_questions": [
                    candidate["canonical_question"]
                    for decision in decisions
                    if decision.route == "NEEDS_CLARIFICATION"
                    for candidate in decision.match.get("candidates", [])[:3]
                    if candidate.get("canonical_question")
                ][:3],
            }
            if clarifying
            else ({} if conversational else context)
        )
        prompt = self.prompts.compose(profile, context=prompt_context)
        response = existing or ResponseRecord(
            response_id=uid(),
            request_id=request["request_id"],
            session_id=request["session_id"],
            turn_id=request["turn_id"],
            turn_revision=request.get("turn_revision", 1),
            response_epoch=request["response_epoch"],
            response_type=kind,
            response_status="GENERATING",
            created_at=now(),
        )
        response = response.model_copy(
            update={
                "context_snapshot": redact(context),
                "prompt_version": str(prompt["version"]),
                "evidence_refs": [
                    ref
                    for payload in payloads
                    for ref in payload.get("evidence_refs", [])
                ],
                "source_task_ids": [item.task_id for item in results],
            }
        )
        self._save(response)
        messages = list(prompt["messages"]) + [
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "user_input": request.get("input_text", ""),
                        "understanding": request.get("semantic", {}),
                        "objectives": [item.model_dump() for item in decisions],
                        "verified_results": payloads,
                    },
                    ensure_ascii=False,
                ),
            }
        ]
        if conversational or clarifying:
            objectives = semantic.get("objectives", [])
            spoken_request = "\n".join(
                item.strip()
                for item in objectives
                if isinstance(item, str) and item.strip()
            )
            latest = (
                request.get("input_text", "").strip()
                or spoken_request
                or str(semantic.get("intent", "")).strip()
            )
            if latest:
                history = [
                    {"role": item["role"], "content": redact(item["content"])}
                    for item in context["messages"]
                    if conversational
                ]
                messages = (
                    list(prompt["messages"])
                    + history
                    + [{"role": "user", "content": latest}]
                )
        settings = self.settings()
        start = time.monotonic()
        self.active[response.response_id] = (
            response.session_id,
            asyncio.current_task(),
        )
        metadata, error = {}, None
        try:
            call = self.gateway.text(
                messages,
                deployment_id=settings.get("text_deployment_id"),
                settings=settings,
            )
            model_task = (
                asyncio.ensure_future(call) if inspect.isawaitable(call) else None
            )
            if model_task is not None:
                self.active[response.response_id] = (response.session_id, model_task)
            generated = await model_task if model_task is not None else call
            generated = (
                generated
                if isinstance(generated, dict)
                else {"content": str(generated)}
            )
            text = generated.get("content", "")
            metadata = {
                key: value for key, value in generated.items() if key != "content"
            }
            if provisional:
                text = engagement_text(text)
                metadata["validation"] = "restricted_acknowledgment_allowlist"
            elif payloads:
                text, validation = grounded_text(
                    text,
                    [
                        payload.get("answer")
                        or json.dumps(payload.get("payload", {}), ensure_ascii=False)
                        for payload in payloads
                    ],
                )
                metadata["validation"] = validation
                qualifications = list(
                    dict.fromkeys(
                        payload.get("source_review_status", "")
                        for payload in payloads
                        if payload.get("source_review_status")
                    )
                )
                if qualifications:
                    text += (
                        "\n\nCatalogue review status: "
                        + "; ".join(qualifications)
                        + "."
                    )
            elif kind == "KNOWLEDGE_UNAVAILABLE":
                text = "The active knowledge catalogue does not contain a reliable answer to that question."
            elif kind == "UNSUPPORTED_REQUEST":
                text = "I don’t have a registered capability to perform that action."
            elif kind == "ERROR":
                text = "The retrieval failed, so I cannot provide a verified answer."
            elif kind == "CLARIFICATION":
                text = text.strip() or "Which topic or item do you mean?"
            if payloads:
                limitations = []
                for decision in decisions:
                    if decision.route == "UNSUPPORTED_ACTION":
                        limitations.append(
                            "I cannot perform this objective: " + decision.text
                        )
                    elif decision.route == "IN_DOMAIN_NO_MATCH":
                        limitations.append(
                            "The catalogue lacks a reliable answer for: "
                            + decision.text
                        )
                    elif decision.route == "NEEDS_CLARIFICATION":
                        limitations.append("Please clarify: " + decision.text)
                if failed:
                    limitations.append(
                        "One retrieval failed; its result is unavailable."
                    )
                text += ("\n\n" + "\n".join(limitations)) if limitations else ""
            if not text.strip():
                raise ValueError("Text model produced an empty response.")
            response = response.model_copy(
                update={
                    "text_content": text.strip(),
                    "response_status": "COMPLETED",
                    "delivery_status": "PUBLISHED_UI",
                    "model_identifier": generated.get("model_identifier")
                    or generated.get("model", {}).get("name")
                    if isinstance(generated.get("model", {}), dict)
                    else generated.get("model_identifier"),
                    "completed_at": now(),
                }
            )
        except asyncio.CancelledError:
            # Shutdown cancels this graph/worker task, rather than only the owned
            # inference child. Preserve GENERATING for durable redelivery and
            # propagate cancellation so the outbox cannot acknowledge unfinished work.
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
            response = response.model_copy(
                update={
                    "response_status": "CANCELLED",
                    "delivery_status": "CANCELLED_BEFORE_PUBLICATION",
                    "text_content": "",
                    "completed_at": now(),
                }
            )
        except Exception as exc:  # noqa: BLE001 — boundary records failure without claiming success
            error = {"message": redact(str(exc)), "type": type(exc).__name__}
            if payloads:
                canonical = "\n\n".join(
                    payload.get("answer")
                    or json.dumps(payload.get("payload", {}), ensure_ascii=False)
                    for payload in payloads
                )
                qualification = "; ".join(
                    dict.fromkeys(
                        p.get("source_review_status", "")
                        for p in payloads
                        if p.get("source_review_status")
                    )
                )
                if qualification:
                    canonical += "\n\nCatalogue review status: " + qualification + "."
                response = response.model_copy(
                    update={
                        "text_content": canonical,
                        "response_status": "COMPLETED",
                        "delivery_status": "PUBLISHED_UI",
                        "completed_at": now(),
                    }
                )
                metadata["validation"] = "canonical_fallback_model_failure"
            else:
                response = response.model_copy(
                    update={
                        "text_content": "The text model is unavailable. Please try again when the configured local deployment is available.",
                        "response_status": "FAILED",
                        "delivery_status": "PUBLISHED_UI",
                        "completed_at": now(),
                    }
                )
        finally:
            self.active.pop(response.response_id, None)
        metadata["operation_latency_ms"] = round((time.monotonic() - start) * 1000, 3)
        metadata["streaming"] = "complete_response_only"
        response = response.model_copy(
            update={"generation_metadata": redact(metadata), "error_metadata": error}
        )
        return self._save(response, publish=True)

    def cancel(self, session_id, turn_id=None, turn_revision=None):
        epoch = self.repository.invalidate(session_id, turn_id, turn_revision or 1)
        count = 0
        for _, (session, task) in list(self.active.items()):
            if session == session_id and task is not None:
                task.cancel()
                count += 1
        return {
            "session_id": session_id,
            "response_epoch": epoch,
            "cancelled_generations": count,
            "durable_tasks_cancelled": False,
        }

    def acknowledge(self, response_id, session_id):
        row = self.repository.db.execute(
            "SELECT payload FROM response_records WHERE response_id=? AND session_id=?",
            (response_id, session_id),
        ).fetchone()
        if not row:
            raise ValueError("Response not found in session.")
        response = ResponseRecord.model_validate_json(row[0])
        if response.delivery_status not in {
            "PUBLISHED_UI",
            "ACKNOWLEDGED_UI",
            "PARTIALLY_PUBLISHED",
        }:
            raise ValueError("Only UI-published responses can be acknowledged.")
        return self._save(
            response.model_copy(update={"delivery_status": "ACKNOWLEDGED_UI"})
        )
