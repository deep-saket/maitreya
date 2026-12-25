"""Actual Module 2 LangGraph and injected Module 3 coordinator."""

import asyncio
import copy
import inspect
import itertools
import json
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from voice_agent.contracts import VoiceProposal
from voice_agent.plugins.base import VerifiedResult
from voice_agent.response.coordinator import ResponseCoordinator
from voice_agent.response.engagement_policy import EngagementInput, EngagementPolicy
from voice_agent.storage import now, redact, uid

from .registry import CapabilityRegistry
from .schemas import ObjectiveDecision, TaskResult, UnderstandingEvent
from .selector import CapabilitySelector
from .task_repository import TaskRepository
from .voice_handoff import VoiceHandoff


class AgentState(TypedDict, total=False):
    request: dict
    input_text: str
    context: dict
    decisions: list[dict]
    tasks: list[dict]
    results: list[dict]
    handler_outcomes: list[dict]
    response: dict
    provisional: bool
    state_version: int
    error: str


class AgentCoordinator:
    def __init__(
        self,
        store,
        gateway,
        prompts,
        registry=None,
        emit=None,
        get_settings=None,
        checkpointer=None,
        voice_handoff_capabilities=(),
    ):
        self.store = store
        self.registry = registry or CapabilityRegistry()
        self.repository = TaskRepository(store)
        self.selector = CapabilitySelector(self.registry)
        self.voice_handoff = VoiceHandoff(self.registry, voice_handoff_capabilities)
        self.responses = ResponseCoordinator(
            self.repository, gateway, prompts, get_settings
        )
        self.emit = emit
        self.get_settings = get_settings or (dict)
        self.request_locks = {}
        self.provisional = {}
        self.voice_drafts: dict[str, dict] = {}
        self.provisional_epochs = {}
        self.provisional_revisions = {}
        self.last_engagement = {}
        builder = StateGraph(AgentState)
        nodes = (
            "ingest_understanding_event",
            "validate_revision",
            "update_request_state",
            "update_provisional_candidates",
            "finalize_committed_request",
            "select_capability",
            "build_task_proposal",
            "validate_task_proposal",
            "retrieve_existing_task",
            "persist_task",
            "dispatch_handler",
            "apply_handler_result",
            "validate_result",
            "persist_task_outcome",
            "build_response_state",
            "publish_response_state",
        )
        for name in nodes:
            builder.add_node(name, self._instrument(name, getattr(self, name)))
        builder.add_edge(START, "ingest_understanding_event")
        builder.add_edge("ingest_understanding_event", "validate_revision")
        builder.add_edge("validate_revision", "update_request_state")
        builder.add_conditional_edges(
            "update_request_state",
            lambda state: "provisional" if state.get("provisional") else "committed",
            {
                "provisional": "update_provisional_candidates",
                "committed": "finalize_committed_request",
            },
        )
        builder.add_edge("update_provisional_candidates", END)
        builder.add_edge("finalize_committed_request", "select_capability")
        builder.add_conditional_edges(
            "select_capability",
            lambda state: (
                "task"
                if any(item["route"] == "SUPPORTED_TASK" for item in state["decisions"])
                else "conversation"
            ),
            {"task": "build_task_proposal", "conversation": "build_response_state"},
        )
        chain = [
            "build_task_proposal",
            "validate_task_proposal",
            "retrieve_existing_task",
            "persist_task",
            "dispatch_handler",
            "apply_handler_result",
            "validate_result",
            "persist_task_outcome",
            "build_response_state",
            "publish_response_state",
        ]
        for left, right in itertools.pairwise(chain):
            builder.add_edge(left, right)
        builder.add_edge("publish_response_state", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    def settings(self):
        settings = self.get_settings()
        return settings.model_dump() if hasattr(settings, "model_dump") else settings

    def _instrument(self, name, fn):
        async def run(state):
            before = copy.deepcopy(state)
            start, span = time.monotonic(), uid()
            self._span(state, name, "running", before, before, start, span)
            try:
                output = await fn(state)
                after = {
                    **state,
                    **output,
                    "state_version": state.get("state_version", 0) + 1,
                }
                self._span(state, name, "completed", before, after, start, span)
                return {**output, "state_version": after["state_version"]}
            except Exception as exc:
                self._span(
                    state,
                    name,
                    "failed",
                    before,
                    {**state, "error": redact(str(exc))},
                    start,
                    span,
                    exc,
                )
                raise

        return run

    def _span(self, state, name, status, before, after, start, span, error=None):
        request = state["request"]
        if (
            self.emit
            and request.get("trace_id")
            and self.store.rows(
                "SELECT id FROM traces WHERE id=?", (request["trace_id"],)
            )
        ):
            self.emit(
                request,
                name,
                status,
                redact(before),
                redact(after),
                start,
                error=error,
                span_id=span,
                graph_node_id=name,
                module_id="module-2",
            )

    async def consume(self, turn, input_text=None, context=None, event_id=None):
        turn = turn.model_dump() if hasattr(turn, "model_dump") else turn
        persisted = self.repository.verify_committed(turn)
        identity = event_id or "turn:" + persisted["turn_id"] + ":" + str(
            persisted.get("turn_revision", 1)
        )
        request_id = persisted["request_id"]
        lock = self.request_locks.setdefault(request_id, asyncio.Lock())
        async with lock:
            request = self.repository.begin(persisted, identity)
            request["input_text"] = input_text or ""
            request["capability_context"] = self.registry.context()
            if self.repository.processed(identity):
                return self.inspect_request(request_id)
            state = {
                "request": request,
                "input_text": input_text or "",
                "context": context
                or self.responses.context(request["session_id"], request_id),
                "provisional": False,
                "state_version": 0,
            }
            await self.graph.ainvoke(
                state,
                {
                    "configurable": {
                        "thread_id": "agent:" + request["session_id"] + ":" + request_id
                    },
                    "recursion_limit": 40,
                },
            )
            self.repository.mark_processed(request)
            return self.inspect_request(request_id)

    def inspect_request(self, request_id):
        row = self.store.db.execute(
            "SELECT payload FROM agent_requests WHERE request_id=?", (request_id,)
        ).fetchone()
        tasks = self.repository.list(request_id=request_id)
        return {
            "request": json.loads(row[0]) if row else None,
            "tasks": [item.model_dump() for item in tasks],
            "results": [
                result.model_dump()
                for task in tasks
                if (result := self.repository.result(task.task_id))
            ],
            "responses": [
                item.model_dump() for item in self.responses.list(request_id=request_id)
            ],
        }

    def voice_draft(self, session_id, turn_id):
        draft = self.voice_drafts.get(session_id)
        return dict(draft) if draft and draft["draft_id"] == turn_id else None

    def clear_voice_draft(self, session_id):
        self.voice_drafts.pop(session_id, None)

    def apply_voice_proposal(
        self, session_id, turn_id, revision, boundary_ms, proposal, expected_version
    ):
        """Apply one suggestion synchronously; no task write or response delivery."""
        proposal = VoiceProposal.model_validate(proposal)
        before = self.voice_draft(session_id, turn_id)
        version = before["version"] if before else 0
        if version != expected_version or (
            before
            and (
                revision < before["revision"]
                or boundary_ms <= before["audio_boundary_ms"]
            )
        ):
            return None
        objective = before["objective"] if before else None
        proposed = redact((proposal.objective or "").strip())
        applied = "no_change"
        if (
            proposed
            and (
                proposal.operation == "add"
                and objective is None
                or proposal.operation == "revise"
                and objective is not None
            )
            and proposed != objective
        ):
            objective, applied = proposed, proposal.operation
        elif proposal.operation == "drop" and objective is not None:
            objective, applied = None, "drop"
        after = {
            "draft_id": turn_id,
            "version": version + 1,
            "revision": revision,
            "audio_boundary_ms": boundary_ms,
            "objective": objective,
            "heard_fragment": redact(proposal.heard_fragment),
        }
        self.voice_drafts[session_id] = after
        return {"before": before, "after": dict(after), "applied": applied}

    def invalidate_provisional(self, session_id, turn_id=None, revision=None):
        self.provisional_epochs[session_id] = (
            self.provisional_epochs.get(session_id, 0) + 1
        )
        self.provisional.pop(session_id, None)
        if turn_id is not None and revision is not None:
            self.provisional_revisions[session_id] = (turn_id, revision)

    async def handle_event(self, event, engagement=None):
        event = UnderstandingEvent.model_validate(event)
        if event.event_type == "TURN_COMMITTED":
            rows = self.store.rows(
                "SELECT payload FROM turns WHERE id=?", (event.turn_id,)
            )
            if not rows:
                raise ValueError("No committed turn exists for this event.")
            turn = json.loads(rows[0]["payload"])
            if (
                turn["turn_revision"] != event.turn_revision
                or turn["request_id"] != event.request_id
                or turn["session_id"] != event.session_id
            ):
                raise ValueError("Stale committed event identity.")
            return await self.consume(turn, event.input_text, event_id=event.event_id)
        key = event.session_id
        old = self.provisional.get(key)
        previous = self.provisional_revisions.get(key)
        if (
            previous
            and previous[0] == event.turn_id
            and previous[1] > event.turn_revision
        ):
            return {"ignored": "stale_revision"}
        if event.event_type != "PROVISIONAL_UNDERSTANDING_UPDATED":
            self.invalidate_provisional(key, event.turn_id, event.turn_revision)
            return self.responses.cancel(key, event.turn_id, event.turn_revision)
        if (
            not old
            or old["turn_id"] != event.turn_id
            or old["turn_revision"] != event.turn_revision
        ):
            self.responses.cancel(key, event.turn_id, event.turn_revision)
        self.provisional_revisions[key] = (event.turn_id, event.turn_revision)
        generation = self.provisional_epochs.get(key, 0) + 1
        self.provisional_epochs[key] = generation
        request = event.model_dump()
        request["response_epoch"] = self.repository.epoch(key)
        request["capability_context"] = self.registry.context()
        state = await self.graph.ainvoke(
            {
                "request": request,
                "input_text": event.input_text,
                "context": self.responses.context(key),
                "provisional": True,
            },
            {
                "configurable": {"thread_id": "draft:" + key + ":" + event.turn_id},
                "recursion_limit": 10,
            },
        )
        if self.provisional_epochs.get(key) != generation:
            return {"ignored": "invalidated_provisional"}
        self.provisional[key] = {**request, "candidates": state["decisions"]}
        result = {"provisional": True, "candidates": state["decisions"], "tasks": []}
        if engagement is not None:
            cfg = self.settings()
            policy = EngagementPolicy(enabled=cfg.get("engagement_enabled", False))
            engagement = (
                EngagementInput(
                    **{
                        **engagement,
                        "last_engagement_at": self.last_engagement.get(key),
                        "now": time.monotonic(),
                    }
                )
                if isinstance(engagement, dict)
                else engagement
            )
            decision = policy.decide(engagement)
            result["engagement_decision"] = decision
            if decision == "GENERATE_BRIEF_ACKNOWLEDGMENT":
                self.last_engagement[key] = time.monotonic()
                # Distinct ephemeral identity; no task nor committed outcome.
                request["request_id"] += ":engagement:" + str(event.turn_revision)
                response = await self.responses.generate(
                    request, [], [], provisional=True
                )
                result["response"] = response.model_dump()
        return result

    def export_graph(self):
        return {
            "module_id": "module-2",
            "source": "compiled_langgraph",
            "graph": self.graph.get_graph().to_json(),
        }

    async def ingest_understanding_event(self, state):
        return {"tasks": [], "results": [], "handler_outcomes": []}

    async def validate_revision(self, state):
        if not state.get("provisional"):
            self.repository.verify_committed(state["request"])
        return {}

    async def update_request_state(self, state):
        return {}

    async def update_provisional_candidates(self, state):
        return {
            "decisions": [
                item.model_dump()
                for item in self.selector.select(
                    state["request"].get("semantic", {}),
                    state.get("input_text", ""),
                    state.get("context", {}),
                )
            ]
        }

    async def finalize_committed_request(self, state):
        return {"request": {**state["request"], "finalized_at": now()}}

    async def select_capability(self, state):
        return await self.update_provisional_candidates(state)

    async def build_task_proposal(self, state):
        # Proposals remain diagnostic graph state until validation has passed.
        return {
            "decisions": [
                ObjectiveDecision.model_validate(item).model_dump()
                for item in state["decisions"]
            ]
        }

    async def validate_task_proposal(self, state):
        for item in state["decisions"]:
            if item["route"] != "SUPPORTED_TASK":
                continue
            definition = self.registry.definition(
                item["capability_id"], item["plugin_id"]
            )
            if (
                not definition
                or definition.execution_type != "READ_ONLY"
                or definition.requires_approval
            ):
                raise ValueError("Unregistered or impermissible task proposal.")
            if item["capability_version"] != definition.capability_version:
                raise ValueError("Capability version changed before task commitment.")
        return {}

    async def retrieve_existing_task(self, state):
        return {
            "tasks": [
                item.model_dump()
                for item in self.repository.list(
                    request_id=state["request"]["request_id"]
                )
            ]
        }

    async def persist_task(self, state):
        tasks = [
            self.repository.create(
                state["request"], ObjectiveDecision.model_validate(item)
            ).model_dump()
            for item in state["decisions"]
            if item["route"] == "SUPPORTED_TASK"
        ]
        return {"tasks": tasks}

    async def dispatch_handler(self, state):
        outcomes = []
        for item in state["tasks"]:
            task = self.repository.get(item["task_id"])
            old = self.repository.result(task.task_id)
            if old:
                outcomes.append(
                    {"task_id": task.task_id, "existing_result": old.model_dump()}
                )
                continue
            task = self.repository.transition(task, "RUNNING")
            definition = self.registry.definition(task.capability_id)
            try:
                if definition is None:
                    raise ValueError("Capability disabled before execution.")
                warm = self.voice_handoff.take(state["request"], task, definition)
                if warm:
                    handoff_id, output = warm
                    outcomes.append(
                        {
                            "task_id": task.task_id,
                            "output": output,
                            "voice_handoff_id": handoff_id,
                        }
                    )
                    continue
                plugin = self.registry.plugins[definition.plugin_id]
                params = dict(task.input_payload)
                catalogue_version = params.pop("catalogue_version", None)
                if inspect.iscoroutinefunction(plugin.execute):
                    call = plugin.execute(
                        task.capability_id, params, catalogue_version=catalogue_version
                    )
                else:
                    call = asyncio.to_thread(
                        plugin.execute,
                        task.capability_id,
                        params,
                        catalogue_version=catalogue_version,
                    )
                output = await asyncio.wait_for(
                    call, timeout=float(definition.timeout_policy.get("seconds", 5))
                )
                output = (
                    output.model_dump() if hasattr(output, "model_dump") else output
                )
                outcomes.append({"task_id": task.task_id, "output": output})
            except Exception as exc:  # noqa: BLE001 — boundary records failure without claiming success
                outcomes.append(
                    {
                        "task_id": task.task_id,
                        "error": {
                            "type": type(exc).__name__,
                            "message": redact(str(exc)),
                        },
                    }
                )
        return {"handler_outcomes": outcomes}

    async def apply_handler_result(self, state):
        return {
            "tasks": [
                self.repository.get(item["task_id"]).model_dump()
                for item in state["tasks"]
            ]
        }

    async def validate_result(self, state):
        results = []
        for outcome in state["handler_outcomes"]:
            if outcome.get("existing_result"):
                results.append(outcome["existing_result"])
                continue
            task = self.repository.get(outcome["task_id"])
            error, payload = outcome.get("error"), {}
            if not error:
                try:
                    result = VerifiedResult.model_validate(outcome["output"])
                    definition = self.registry.definition(task.capability_id)
                    if (
                        not result.verified
                        or result.capability_id != task.capability_id
                        or definition is None
                        or result.plugin_id != definition.plugin_id
                    ):
                        raise ValueError(
                            "Handler returned an invalid capability identity or unverified result."
                        )
                    if (
                        task.input_payload.get("catalogue_version")
                        and result.catalogue_version
                        != task.input_payload["catalogue_version"]
                    ):
                        raise ValueError(
                            "Handler returned a different catalogue version."
                        )
                    if (
                        task.input_payload.get("knowledge_key")
                        and result.knowledge_key != task.input_payload["knowledge_key"]
                    ):
                        raise ValueError("Handler returned a different knowledge key.")
                    if not result.answer and not result.payload:
                        raise ValueError("Handler returned no answer or result data.")
                    payload = result.model_dump()
                except Exception as exc:  # noqa: BLE001 — boundary records failure without claiming success
                    error = {"type": type(exc).__name__, "message": redact(str(exc))}
            result = TaskResult(
                result_id=uid(),
                task_id=task.task_id,
                status="FAILED" if error else "COMPLETED",
                result_payload=payload,
                evidence_refs=payload.get("evidence_refs", []),
                handler_version=payload.get("handler_version", task.capability_version),
                catalogue_version=payload.get("catalogue_version"),
                execution_timestamp=now(),
                validation_status="REJECTED" if error else "VALIDATED",
                error_metadata=error,
            )
            results.append(result.model_dump())
        return {"results": results}

    async def persist_task_outcome(self, state):
        for item in state["results"]:
            result = TaskResult.model_validate(item)
            if not self.repository.result(result.task_id):
                self.repository.finish(self.repository.get(result.task_id), result)
        return {
            "tasks": [
                item.model_dump()
                for item in self.repository.list(
                    request_id=state["request"]["request_id"]
                )
            ]
        }

    async def build_response_state(self, state):
        response = await self.responses.generate(
            state["request"],
            [ObjectiveDecision.model_validate(item) for item in state["decisions"]],
            [TaskResult.model_validate(item) for item in state.get("results", [])],
        )
        return {"response": response.model_dump()}

    async def publish_response_state(self, state):
        # Publication has an atomic epoch guard in ResponseCoordinator._save.
        return {"response": state["response"]}
