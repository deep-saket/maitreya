import asyncio
import copy
import inspect
import json
import re
import time
from contextvars import ContextVar
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .contracts import (
    NON_FINAL_UNDERSTANDING_ERROR,
    PAUSE_NOT_CONFIRMED,
    VOICE_FINAL_TIMEOUT,
    VOICE_REFERENCE_REQUIRED,
    CommittedUnderstandingState,
    Input,
    SemanticUnderstandingState,
    Settings,
    TraceEvent,
)
from .foundation import validate_audio
from .observability.state_diff import state_diff
from .storage import now, redact, uid
from .voice_preliminary import is_listener_instruction, is_voice_fragment

FIXTURES = {
    "travel": {
        "version": "travel-v1",
        "conversation_history": [],
        "thread_state": {},
        "active_tasks": [],
        "pending_approvals": [],
        "user_preferences": {"currency": "INR"},
        "personal_memory": {},
    }
}


class AgentState(TypedDict, total=False):
    input: dict
    context: dict
    result: dict
    semantic: dict
    committed: dict
    error: str
    state_version: int
    trace_id: str
    request_id: str
    turn_id: str
    session_id: str
    configuration: dict
    turn_revision: int
    draft_turn_id: str | None
    response_epoch: int | None
    input_mode: str
    pause_confirmation: bool
    started_at: float
    audio_duration: float | None


AUTOMATIC_VOICE_INFERENCE_SECONDS = 12


class Engine:
    def __init__(self, store, gateway, checkpointer=None):
        self.store, self.gateway = store, gateway
        self.locks = {}
        self.capability_context_provider = None
        self.on_committed = None
        self.on_input_started = None
        self.on_provisional = None
        self.on_voice_event = None
        self.audio_context = ContextVar("audio", default=None)
        self.commit_guard = ContextVar("commit_guard", default=None)
        builder = StateGraph(AgentState)
        for name in ("context", "infer", "validate", "commit", "failure"):
            builder.add_node(name, self.instrument(name, getattr(self, name)))
        builder.add_edge(START, "context")
        builder.add_conditional_edges(
            "context",
            lambda s: "failure" if s.get("error") else "infer",
            {"failure": "failure", "infer": "infer"},
        )
        builder.add_conditional_edges(
            "infer",
            lambda s: "failure" if s.get("error") else "validate",
            {"failure": "failure", "validate": "validate"},
        )
        builder.add_conditional_edges(
            "validate",
            lambda s: "failure" if s.get("error") else "commit",
            {"failure": "failure", "commit": "commit"},
        )
        builder.add_edge("commit", END)
        builder.add_edge("failure", END)
        self.graph = builder.compile(checkpointer=checkpointer)

    def emit(
        self,
        state,
        node,
        status,
        before,
        after,
        start,
        error=None,
        event_type=None,
        span_id=None,
        graph_node_id=None,
        module_id="module-1",
    ):
        if draft_id := state.get("draft_turn_id"):
            after = {**after, "call_draft_id": draft_id}
        previous = self.store.rows(
            "SELECT payload FROM events WHERE trace_id=? ORDER BY seq DESC LIMIT 1",
            (state["trace_id"],),
        )
        previous = json.loads(previous[0]["payload"]) if previous else None
        diff = state_diff(before, after)
        event = TraceEvent(
            event_id=uid(),
            trace_id=state["trace_id"],
            span_id=span_id or uid(),
            correlation_id=state["request_id"],
            causation_id=previous["event_id"] if previous else None,
            session_id=state["session_id"],
            thread_id=state["turn_id"],
            turn_id=state["turn_id"],
            request_id=state["request_id"],
            component_id=node,
            module_id=module_id,
            graph_node_id=graph_node_id
            or (
                node
                if node in ("context", "infer", "validate", "commit", "failure")
                else None
            ),
            producer_sequence=previous["producer_sequence"] + 1 if previous else 1,
            turn_revision=after.get("turn_revision", state.get("turn_revision", 1)),
            event_type=event_type
            or (
                "TURN_COMMITTED"
                if node == "commit" and status == "completed"
                else node.upper() + "_" + status.upper()
            ),
            execution_status=status,
            monotonic_start=start,
            monotonic_end=time.monotonic(),
            wall_clock_timestamp=now(),
            state_version_before=before.get("state_version", 0),
            state_version_after=after.get("state_version", 0),
            state_before=redact(before),
            state_after=redact(after),
            state_diff=redact(diff),
            input=redact(before),
            output=redact(after),
            error_metadata={"message": str(error)} if error else None,
        ).model_dump()
        self.store.event(event)

    def instrument(self, name, fn):
        async def run(state):
            before = copy.deepcopy(state)
            start = time.monotonic()
            span_id = uid()
            self.emit(state, name, "running", before, before, start, span_id=span_id)
            try:
                patch = await fn(state)
                patch["state_version"] = state.get("state_version", 0) + 1
                self.emit(
                    state,
                    name,
                    "failed" if patch.get("error") else "completed",
                    before,
                    {**state, **patch},
                    start,
                    patch.get("error"),
                    span_id=span_id,
                )
                return patch
            except Exception as e:  # noqa: BLE001 — transport/graph boundary records unexpected failures
                patch = {
                    "error": redact(str(e)),
                    "state_version": state.get("state_version", 0) + 1,
                }
                self.emit(
                    state,
                    name,
                    "failed",
                    before,
                    {**state, **patch},
                    start,
                    str(e),
                    span_id=span_id,
                )
                return patch

        return run

    async def context(self, s):
        cfg = Settings(**s["configuration"])
        value = (
            copy.deepcopy(FIXTURES[cfg.fixture_id])
            if cfg.context_provider == "fixture"
            else {
                "version": "empty-v1",
                "conversation_history": [],
                "thread_state": {},
                "active_tasks": [],
                "pending_approvals": [],
                "user_preferences": {},
                "personal_memory": {},
            }
        )
        if self.capability_context_provider:
            value.update(self.capability_context_provider(s["session_id"], cfg))
        return {"context": value}

    async def infer(self, s):
        item = Input(**{**s["input"], "audio": self.audio_context.get()})
        args = (
            {"profile_override": "module1_pause_confirmation"}
            if s.get("pause_confirmation")
            else {}
        )
        cfg = Settings(**s["configuration"])
        try:
            if item.audio and item.boundary == "automatic_turn":
                async with asyncio.timeout(
                    min(cfg.timeout_seconds, AUTOMATIC_VOICE_INFERENCE_SECONDS)
                ):
                    result = await self.gateway.understand(
                        item, cfg, s["context"], **args
                    )
            else:
                result = await self.gateway.understand(item, cfg, s["context"], **args)
        except TimeoutError:
            if item.audio and item.boundary == "automatic_turn":
                raise ValueError(VOICE_FINAL_TIMEOUT) from None
            raise
        return {"result": redact(result)}

    async def validate(self, s):
        semantic = SemanticUnderstandingState.model_validate(s["result"]["semantic"])
        if s["input_mode"] == "audio":
            objectives = [
                x
                for x in semantic.objectives
                if not (is_listener_instruction(x) or is_voice_fragment(x))
            ]
            if len(objectives) != len(semantic.objectives) or is_listener_instruction(
                semantic.intent
            ):
                if not objectives:
                    raise ValueError(
                        PAUSE_NOT_CONFIRMED
                        if s.get("pause_confirmation")
                        else NON_FINAL_UNDERSTANDING_ERROR
                    )
                semantic = semantic.model_copy(
                    update={"objectives": objectives, "intent": "; ".join(objectives)}
                )
        if s["input_mode"] == "audio" and semantic.speech_act == "clarification_needed":
            raise ValueError(VOICE_REFERENCE_REQUIRED)
        if s["input_mode"] == "audio" and semantic.objectives:
            if s["input"].get("boundary") == "automatic_turn" and any(
                re.search(
                    r"\bcompare\b.+\b(?:with|to|and)$",
                    x.strip().rstrip("?.!,… ").lower(),
                )
                for x in semantic.objectives
            ):
                raise ValueError(
                    PAUSE_NOT_CONFIRMED
                    if s.get("pause_confirmation")
                    else NON_FINAL_UNDERSTANDING_ERROR
                )
            no_history = (
                not s.get("context", {}).get("conversation_context", {}).get("messages")
            )
            standalone_reference = (
                no_history
                and len(semantic.objectives) == 1
                and not semantic.objectives[0]
                .strip()
                .rstrip(".? ")
                .lower()
                .endswith((" and", " with", " for", " or"))
                and re.fullmatch(
                    r"(?:what|how) (?:is|was|are|were) (?:its|their) [A-Za-z][A-Za-z -]{1,60}[?.]?",
                    semantic.objectives[0].strip(),
                    re.IGNORECASE,
                )
            )
            if standalone_reference:
                raise ValueError(VOICE_REFERENCE_REQUIRED)
        if s.get("pause_confirmation") and (
            s["result"]["semantic"].get("understanding_status") != "FINAL"
            or not semantic.objectives
            or not all(text.strip() for text in semantic.objectives)
        ):
            raise ValueError(PAUSE_NOT_CONFIRMED)
        incomplete_audio = s["input_mode"] == "audio" and (
            semantic.speech_act.strip().casefold().replace("-", "_").replace(" ", "_")
            in {
                "incomplete",
                "unfinished",
                "thinking_pause",
                "question_forming",
                "request_forming",
            }
        )
        if semantic.understanding_status != "FINAL" or incomplete_audio:
            if (
                s["input_mode"] == "audio"
                and not incomplete_audio
                and semantic.objectives
                and any(
                    re.search(
                        r"\b(?:referent|reference|refers|pronoun|antecedent)\b"
                        r"|\b(?:which|unspecified) (?:model|topic|paper)\b",
                        ambiguity,
                        re.IGNORECASE,
                    )
                    for ambiguity in semantic.ambiguities
                )
            ):
                raise ValueError(VOICE_REFERENCE_REQUIRED)
            raise ValueError(NON_FINAL_UNDERSTANDING_ERROR)
        return {"semantic": semantic.model_dump()}

    async def commit(self, s):
        guard = self.commit_guard.get()
        if guard:
            current = guard()
            if inspect.isawaitable(current):
                current = await current
            if not current:
                raise ValueError("Stale turn revision rejected before commitment.")
        if s.get("error"):
            raise ValueError("Cannot commit invalid state.")
        turn = {
            "turn_id": s["turn_id"],
            "trace_id": s["trace_id"],
            "request_id": s["request_id"],
            "session_id": s["session_id"],
            "semantic": s["semantic"],
            "context_version": s["context"]["version"],
            "configuration_version": s["configuration"]["version"],
            "model": s["result"]["model"],
            "commitment_status": "committed",
            "turn_revision": s.get("turn_revision", 1),
            "call_draft_id": s.get("draft_turn_id"),
            "response_epoch": s.get("response_epoch"),
            "created_at": now(),
            "input_mode": s["input_mode"],
            "audio_duration": s.get("audio_duration"),
            "end_to_commit_latency_ms": round(
                (time.monotonic() - s["started_at"]) * 1000
            ),
            "boundary": s["input"]["boundary"],
            "audio_retained": False,
            "latency_ms": s["result"]["latency_ms"],
            "prompt_references": {
                s["result"]["prompt"]["prompt_id"]: s["result"]["prompt"]["version"]
            }
            if s["result"].get("prompt")
            else {},
            "capability_context_version": s["context"]
            .get("capability_context", {})
            .get("version"),
        }
        turn = CommittedUnderstandingState.model_validate(turn).model_dump()
        self.store.commit(turn)
        return {"committed": turn}

    async def failure(self, s):
        return {"error": s.get("error", "Unknown inference failure")}

    async def execute(
        self,
        session_id,
        item,
        settings,
        guard=None,
        revision=1,
        pause_confirmation=False,
        call_draft_id=None,
        listener_clip_id=None,
    ):
        result = await self._execute(
            session_id,
            item,
            settings,
            guard,
            revision,
            pause_confirmation,
            call_draft_id,
            listener_clip_id,
        )
        if result.get("turn") and self.on_committed:
            await self.on_committed(result["turn"])
        return result

    async def _execute(
        self,
        session_id,
        item,
        settings,
        guard=None,
        revision=1,
        pause_confirmation=False,
        call_draft_id=None,
        listener_clip_id=None,
    ):
        if not item.audio and (not item.text or not item.text.strip()):
            raise ValueError("Nonempty text or PCM WAV audio is required.")
        duration = validate_audio(item.audio)[1] if item.audio else None
        if duration is not None and duration > settings.max_audio_seconds:
            raise ValueError("Audio exceeds configured turn duration.")
        if item.text:
            item = item.model_copy(update={"text": redact(item.text)})
        lock = self.locks.setdefault(session_id, asyncio.Lock())
        if lock.locked():
            raise ValueError("This session already has an active turn.")
        async with lock:
            rows = self.store.rows("SELECT * FROM sessions WHERE id=?", (session_id,))
            if not rows or rows[0]["status"] == "closed":
                raise ValueError("Session not found or closed.")
            started = (
                self.on_input_started(session_id, revision)
                if self.on_input_started
                else None
            )
            state = {
                "response_epoch": started.get("response_epoch")
                if isinstance(started, dict)
                else None,
                "input": item.model_dump(),
                "configuration": settings.model_dump(),
                "trace_id": uid(),
                "request_id": uid(),
                "turn_id": uid(),
                "session_id": session_id,
                "state_version": 0,
                "turn_revision": revision,
                "draft_turn_id": call_draft_id,
                "input_mode": "audio" if item.audio else "text",
                "pause_confirmation": pause_confirmation,
                "started_at": time.monotonic(),
                "audio_duration": duration,
            }
            retained = item.model_dump(exclude={"audio"})
            retained["replay_available"] = not bool(item.audio)
            if call_draft_id:
                retained["call_draft_id"] = call_draft_id
            if listener_clip_id:
                retained["listener_clip_id"] = listener_clip_id
            self.store.write(
                "INSERT INTO traces VALUES(?,?,?,?,?,?,?)",
                (
                    state["trace_id"],
                    session_id,
                    state["request_id"],
                    json.dumps(redact(retained)),
                    json.dumps(settings.model_dump()),
                    now(),
                    "running",
                ),
            )
            self.store.write(
                "UPDATE sessions SET status='processing' WHERE id=?", (session_id,)
            )
            start = time.monotonic()
            self.emit(
                state,
                "input",
                "completed",
                {},
                {
                    "input_mode": "audio" if item.audio else "text",
                    "boundary": item.boundary,
                    "bypassed": ["VAD", "acoustic turn detection"]
                    if not item.audio
                    else [],
                },
                start,
                event_type="INPUT_ACCEPTED",
            )
            try:
                # Raw audio is never placed in the durable LangGraph checkpoint.
                # The request-local adapter supplies it only while this invocation runs.
                audio = item.audio
                state["input"].pop("audio", None)
                token = None
                guard_token = self.commit_guard.set(guard)
                if audio:
                    token = self.audio_context.set(audio)
                try:
                    result = await self.graph.ainvoke(
                        state, {"configurable": {"thread_id": state["turn_id"]}}
                    )
                finally:
                    self.commit_guard.reset(guard_token)
                    if token is not None:
                        self.audio_context.reset(token)
                self.store.write(
                    "UPDATE traces SET status=? WHERE id=?",
                    (
                        "failed" if result.get("error") else "completed",
                        state["trace_id"],
                    ),
                )
                return {
                    "trace_id": state["trace_id"],
                    "request_id": state["request_id"],
                    "turn": result.get("committed"),
                    "error": result.get("error"),
                }
            except BaseException:
                self.store.write(
                    "UPDATE traces SET status='aborted' WHERE id=?",
                    (state["trace_id"],),
                )
                raise
            finally:
                self.store.write(
                    "UPDATE sessions SET status='idle' WHERE id=? AND status='processing'",
                    (session_id,),
                )

    def export_graph(self):
        g = self.graph.get_graph()
        return {
            "id": "understanding",
            "kind": "actual LangGraph",
            "nodes": [{"id": str(k), "label": str(k)} for k in g.nodes],
            "edges": [
                {
                    "source": e.source,
                    "target": e.target,
                    "conditional": e.conditional,
                    "label": str(e.data or ""),
                }
                for e in g.edges
            ],
        }
