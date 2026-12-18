# System architecture

The implemented core covers perception, read-only capability tasks and conversational text responses. CLI and FastAPI share the Engine, task coordinator, plugin registry and response coordinator. The browser renders their records and actual compiled graphs.

Flow: typed text or bounded PCM audio → Module 1 context/inference/validation → atomic SQLite committed turn and outbox → configured Redis or explicit in-process transport → Module 2 capability selection/task graph → validated plugin result → Module 3 Foundation text response → epoch-guarded UI publication and acknowledgment. Typed text bypasses acoustic stages. Audio VAD and turn checks remain outside LangGraph.

The replaceable research plugin imports the supplied catalogue and provides read-only QA/paper retrieval. Generic orchestration depends on its protocol, never the demo implementation. Disabling the plugin leaves ordinary text conversation available through the configured Foundation deployment.

SQLite owns committed records, tasks, results, prompt versions, configuration and response epochs. Redis streams coordinate delivery and hold disposable TTL projections. LangGraph uses a separate SQLite checkpointer. Raw live audio stays in memory and never enters graph checkpoints. Task/result/outbox updates share application transactions; checkpoints do not share those transactions.

Enterprise tools, general workflow planning, permissions for consequential actions, personal memory, independent reminders, TTS and actual assistant playback remain future work. Native model token/audio streaming and neural cache reuse are unsupported by the current gateway contract. Experimental partial-WAV snapshots are separately labeled and disabled by default.

See [module architecture and ownership](streaming-tasks-architecture.md), [Redis delivery/recovery](redis-coordination.md), [research plugin](research-demo-plugin.md), [LangGraph topology](langgraph-execution.md) and [implementation ledger](implementation-status.md). The versioned conceptual registry in architecture.py remains separate from executable graphs exported by Engine and AgentCoordinator.
