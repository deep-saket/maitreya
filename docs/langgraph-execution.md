# LangGraph execution

`Engine` in `voice_agent/src/voice_agent/core.py` defines the Module 1 StateGraph used by HTTP, audio ingestion and CLI. `/api/v1/graphs/understanding` exports the compiled graph. No second frontend graph definition exists.

Nodes: context snapshots an empty or fixture provider; infer calls the exact Foundation deployment; validate checks SemanticUnderstandingState; commit atomically persists a unique semantic turn/outbox; failure preserves error state. Edges after infer and validate select failure when an error exists. Start/context/infer and commit/end are unconditional. There are no retries or repair-model calls.

Instrumentation records running and completion/failure events with immutable before/after values and JSON field diffs. Each node increments state_version. Component IDs match registry IDs. Inputs and outputs are observable contract data, never private chain-of-thought.

Checkpoints use AsyncSqliteSaver. Each turn has its own thread ID and shares a parent session identity. Full audio remains in a request-local ContextVar and is removed from graph input before checkpointing. Checkpoints preserve graph state; startup marks interrupted traces aborted and does not silently reissue model requests.

Session close invalidates commitment. The continuous controller cancels pending work on detected speech resumption and supplies a revision guard checked before commit. This is implemented but still needs real audio-watermark qualification. Retry edges and controlled execution stepping are not implemented; the UI must not invent them. Real-time audio workers remain outside LangGraph.

Official reference: [LangGraph SQLite checkpoint API](https://reference.langchain.com/python/langgraph/checkpoints).

## Module 2 graph

AgentCoordinator exports its compiled StateGraph through /api/v1/graphs/orchestration. The actual nodes are ingest_understanding_event → validate_revision → update_request_state, then either update_provisional_candidates → END or finalize_committed_request → select_capability. Conversational routes go directly to build_response_state. Supported task routes traverse build_task_proposal → validate_task_proposal → retrieve_existing_task → persist_task → dispatch_handler → apply_handler_result → validate_result → persist_task_outcome → build_response_state → publish_response_state → END. Conditional edges are exported from the compiler, not a manually drawn execution diagram.

Provisional paths cannot persist tasks. Committed identity/revision is checked against SQLite. Handler exceptions become validated failed outcomes; unexpected graph exceptions produce failed node spans and remain pending for outbox recovery. There is no invented error-handling node or interactive execution stepping. Module 3 response generation runs within build_response_state and applies an atomic epoch guard on publication. Module 2 spans carry actual graph_node_id/module_id and the originating trace identity.

Sources: [graph](../voice_agent/src/voice_agent/orchestration/graph.py), [task repository](../voice_agent/src/voice_agent/orchestration/task_repository.py), [response coordinator](../voice_agent/src/voice_agent/response/coordinator.py).
