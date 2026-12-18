# State contracts

The authoritative Pydantic definitions are in [contracts.py](../voice_agent/src/voice_agent/contracts.py). `/api/v1/contracts` exports their JSON schemas; `/openapi.json` describes typed HTTP endpoints. Do not maintain a second handwritten schema reference in the UI.

| Contract | Responsibility |
|---|---|
| `Input` | Text or inline PCM WAV, exact deployment selection and input-boundary type; transport routes enforce the appropriate modality |
| `SemanticUnderstandingState` | Speech act, intent, objectives, entities, parameters, constraints, dependencies, corrections and ambiguities; extra fields forbidden |
| `CommittedUnderstandingState` | Validated semantics with context/configuration versions, model identity, IDs, revision, boundary, duration and measured latency; audio retention is false |
| `ExecutionResult` | Request/trace IDs and either a committed turn or an execution error |
| `SessionRecord` | Session identity, creation time and lifecycle status |
| `Settings` | Versioned model/context selection, inference limits, audio maximum and automatic pause/turn thresholds |
| `ModelContext` | Versioned empty/fixture snapshot categories; automatic memory retrieval is not implemented |
| `ModelCapabilities` | Registered identity, advertised modalities, readiness, observed verification and explicit unsupported features |
| `NeuralContextReference` | Explicit unsupported state; no reusable neural handle is claimed |
| `TraceEvent` | Span/event identity, ordering, correlation/causation, component/graph identity, revision, timestamps, state versions, snapshots, diffs and failures |
| `EventEnvelope` | Versioned telemetry event with global sequence |
| `StateMutation` | Added/removed/modified field with before/after values |

`AgentState` is the graph's TypedDict in [core.py](../voice_agent/src/voice_agent/core.py). Graph node patches own its mutations. Raw audio is request-local and excluded from durable graph state. A retained trace is an observation of state, not a second authority.

The typed classes now exist, but not every dictionary inspection/transport boundary uses a dedicated nested model. Mutation diffs recursively identify changed fields with JSON-pointer paths, including null-valued additions/removals. Frontend contracts are generated from OpenAPI. Full integration of all nested metadata and a dedicated outbox schema remain tracked work. Changing a contract requires compatibility review, tests and a documentation update.

Frontend API types are generated into voice_agent/frontend/src/generated/api.ts from docs/openapi.json. `make contracts` regenerates both from the actual FastAPI application; `make contracts-check` rejects schema drift. Settings and committed-turn UI code use these generated types. Transport-specific isolated context, replay and settings patch contracts are in backend/api_contracts.py.
