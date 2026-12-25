"""Versioned conceptual registry; execution topology comes only from compiled LangGraph."""

SYSTEM = [
    ("microphone", "Microphone input", "partial"),
    ("module-1", "Audio Perception & Semantic Understanding", "partial"),
    ("workflow", "Workflow Selector", "planned"),
    ("tasks", "Stateful Task Graph", "planned"),
    ("permissions", "Schema & Permission Engine", "planned"),
    ("tools", "Tool Execution", "planned"),
    ("dialogue", "Dialogue Generation", "planned"),
    ("reply", "Reply Coordinator", "planned"),
    ("tts", "Optional Foundation speech generation", "partial"),
    ("playback", "Browser PCM playback / interruption", "partial"),
    ("recorder", "Context Recorder", "planned"),
    ("builder", "Context Builder", "planned"),
    ("context-store", "Context Storage", "planned"),
    ("jobs", "Task & Job Storage", "planned"),
    ("reminders", "Independent Reminder Worker", "planned"),
    ("interruptions", "Interruption interfaces", "interface only"),
]
MODULE = [
    ("acquisition", "Microphone acquisition", "implemented"),
    ("preprocessing", "Audio preprocessing", "implemented"),
    ("resampling", "Explicit 16 kHz resampling", "implemented"),
    ("ring", "Audio ring buffer", "planned"),
    ("buffer", "Bounded active-turn buffer", "implemented"),
    ("vad", "Foundation VAD adapter", "partial"),
    ("stream-controller", "Audio stream controller", "partial"),
    ("turn-detector", "Foundation turn detector adapter", "partial"),
    ("infer", "Audio-language model adapter", "implemented"),
    ("encoder", "Audio encoder observability", "unavailable"),
    ("prefill", "Incremental multimodal prefill", "unavailable"),
    ("neural-context", "Neural context reuse", "unavailable"),
    ("context", "Empty / fixture context provider", "implemented"),
    ("voice-controller", "Automatic voice controller", "partial"),
    ("barrier", "Manual / analyzed-audio finalization barrier", "implemented"),
    ("semantic", "Semantic understanding generation", "implemented"),
    ("validate", "Pydantic schema validation", "implemented"),
    ("commit", "Transactional turn commitment", "implemented"),
    ("sqlite", "SQLite persistence", "implemented"),
    ("outbox", "Transactional event outbox", "partial"),
    ("interruption", "Interruption publication interface", "interface only"),
    ("downstream", "Downstream consumer interface", "planned"),
    ("failure", "Failure handling", "implemented"),
]


def component(id, label, status, module):
    speech_source = {
        "tts": "voice_agent/src/voice_agent/synthesis.py",
        "playback": "voice_agent/frontend/src/AssistantPlayback.ts",
        "speech-output": "voice_agent/src/voice_agent/voice_speaker.py",
    }.get(id)
    return {
        "id": id,
        "module_id": module,
        "label": label,
        "description": label
        + ". See implementation status and source references before relying on this component.",
        "status": status,
        "category": "component",
        "input_contract": "Input" if id == "infer" else "AgentState",
        "output_contract": "SemanticUnderstandingState"
        if id in ("infer", "validate")
        else "AgentState",
        "state_owner": id,
        "dependencies": [],
        "source": speech_source
        or (
            "voice_agent/src/voice_agent/core.py"
            if id in ("context", "infer", "validate", "commit", "failure")
            else "voice_agent/src/voice_agent/voice.py"
            if id in ("voice-controller", "barrier", "stream-controller", "buffer")
            else "voice_agent/src/voice_agent/foundation.py"
            if id in ("vad", "turn-detector")
            else "voice_agent/src/voice_agent/storage.py"
            if id in ("sqlite", "outbox")
            else "voice_agent/frontend/src/audio.ts"
            if id in ("acquisition", "preprocessing", "resampling")
            else "docs/module-01-architecture.md"
        ),
        "documentation": "adr/0010-spoken-replies"
        if speech_source
        else "module-01-architecture",
        "graph_node_ids": [id]
        if id in ("context", "infer", "validate", "commit", "failure")
        else [],
        "model_identifiers": "Resolved at runtime through Foundation gateway"
        if id in ("infer", "vad", "turn-detector")
        else None,
    }


EXTRA_SYSTEM = [
    ("module-2", "Capability Selection & Task Orchestration", "implemented"),
    ("module-3", "Text Response & Engagement", "implemented"),
    ("capability-registry", "Capability Registry", "implemented"),
    ("prompt-registry", "Prompt Registry", "implemented"),
    ("redis", "Redis Streams / projections", "partial"),
    ("demo-plugin", "Replaceable research plugin", "implemented"),
]
MODULE2 = [
    ("ingest", "Committed / provisional event consumer", "implemented"),
    ("selector", "Capability selection", "implemented"),
    ("task-proposal", "Task proposal and validation", "implemented"),
    ("task-repository", "Durable tasks / results / event deduplication", "implemented"),
    ("handler", "Injected read-only handler dispatch", "implemented"),
    ("result-validation", "Verified result validation", "implemented"),
    ("response-state", "Response state publication", "implemented"),
]
MODULE3 = [
    ("engagement", "Deterministic engagement policy", "implemented"),
    ("response-context", "Bounded published conversation context", "implemented"),
    ("early-response", "Chunk response proposals and provenance checks", "implemented"),
    ("response-prompt", "Pinned prompt composition", "implemented"),
    ("text-model", "Text-only Foundation model adapter", "implemented"),
    ("grounding", "Conservative canonical grounding gate", "implemented"),
    ("epochs", "Response epoch cancellation / UI acknowledgement", "implemented"),
    ("token-streaming", "Native token streaming", "unavailable"),
    ("speech-output", "Optional published-reply speech", "partial"),
]


def registry(level="system"):
    if level in ("module-2", "module-3"):
        items = MODULE2 if level == "module-2" else MODULE3
        nodes = [component(*item, level) for item in items]
        for node in nodes:
            node["source"] = (
                "voice_agent/src/voice_agent/voice_speaker.py"
                if node["id"] == "speech-output"
                else "voice_agent/src/voice_agent/response/early.py"
                if node["id"] == "early-response"
                else "voice_agent/src/voice_agent/orchestration/graph.py"
                if level == "module-2"
                else "voice_agent/src/voice_agent/response/coordinator.py"
            )
            node["documentation"] = "streaming-tasks-architecture"
        return {
            "version": 2,
            "id": level,
            "kind": "conceptual module architecture",
            "nodes": nodes,
            "edges": [
                {"source": left[0], "target": right[0], "label": "data / control"}
                for left, right in __import__("itertools").pairwise(items)
                if right[2] != "unavailable"
            ],
        }
    items = SYSTEM + EXTRA_SYSTEM if level == "system" else MODULE
    edges = (
        [
            ("microphone", "module-1", "data"),
            ("module-1", "workflow", "event publication"),
            ("workflow", "tasks", "control"),
            ("tasks", "permissions", "control"),
            ("permissions", "tools", "control"),
            ("tools", "dialogue", "data"),
            ("dialogue", "reply", "data"),
            ("reply", "tts", "control"),
            ("tts", "playback", "data"),
            ("module-1", "recorder", "event publication"),
            ("recorder", "context-store", "persistence"),
            ("builder", "context-store", "context retrieval"),
            ("builder", "module-1", "context retrieval"),
            ("tasks", "jobs", "persistence"),
            ("reminders", "jobs", "persistence"),
            ("interruptions", "reply", "control"),
        ]
        if level == "system"
        else [
            ("acquisition", "preprocessing", "data"),
            ("preprocessing", "resampling", "data"),
            ("resampling", "buffer", "data"),
            ("buffer", "vad", "data"),
            ("vad", "stream-controller", "control"),
            ("stream-controller", "turn-detector", "data"),
            ("turn-detector", "voice-controller", "control"),
            ("buffer", "barrier", "data"),
            ("barrier", "infer", "control"),
            ("context", "infer", "context retrieval"),
            ("infer", "semantic", "data"),
            ("semantic", "validate", "data"),
            ("validate", "commit", "control"),
            ("commit", "sqlite", "persistence"),
            ("commit", "outbox", "event publication"),
            ("outbox", "downstream", "future dependency"),
            ("prefill", "infer", "optional model-state reuse"),
        ]
    )
    if level == "system":
        edges.extend(
            [
                ("module-1", "module-2", "committed / provisional events"),
                ("module-2", "module-3", "verified results / response directives"),
                ("capability-registry", "module-1", "capability context"),
                ("prompt-registry", "module-3", "pinned prompts"),
                ("module-2", "demo-plugin", "injected handler"),
                ("module-2", "redis", "outbox / streams"),
            ]
        )
    return {
        "version": 2,
        "id": level,
        "kind": "conceptual architecture",
        "nodes": [
            component(*i, "system" if level == "system" else "module-1") for i in items
        ],
        "edges": [{"source": a, "target": b, "label": c} for a, b, c in edges],
    }
