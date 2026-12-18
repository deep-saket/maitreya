# Additional Requirement: Voice Agent Development Studio

## 35. Objective

Implement a complete local web-based development and research interface for the voice agent project.

The UI must not be limited to a conversational chatbot.

It must function as a Voice Agent Development Studio through which a researcher or engineer can:

- Interact with the agent using text and speech.
- Explore the complete system architecture.
- Drill down into individual modules.
- Inspect actual LangGraph execution graphs.
- Inspect individual component and node inputs and outputs.
- Observe state mutations in real time.
- Inspect model inference results.
- Replay previous executions.
- Test individual models and components independently.
- Inspect persistent and ephemeral state.
- Review evaluation metrics.
- Read technical documentation.
- Modify supported runtime configuration.

The application should be extensible as additional modules of the voice agent are implemented.

Do not implement future agent capabilities solely to make the UI appear complete.

Represent future modules honestly as planned, disabled or not implemented.

---

## 36. Technology stack

Use a modern local web application architecture.

### Backend

- Python.
- FastAPI.
- LangGraph.
- Pydantic.
- SQLite.
- AsyncIO.
- WebSockets for real-time bidirectional communication.
- REST APIs for historical records, configuration, documentation and evaluation results.

Integrate with the existing Python implementation.

Do not create a second independent implementation of the voice agent for the UI.

### Frontend

Use:

- React.
- TypeScript.
- Vite.
- Tailwind CSS or an equivalent maintainable styling system.
- React Flow, preferably the current `@xyflow/react` package, for interactive graph visualization.
- Zustand or an equivalent lightweight frontend state-management solution.
- TanStack Query or an equivalent API-state management solution.
- Monaco Editor or a lightweight structured JSON viewer.
- Recharts or an equivalent charting library.
- Lucide icons.

Inspect the existing repository and reuse its frontend stack where appropriate.

Verify actual dependency compatibility and pin tested versions.

All application assets must be available locally after installation.

Do not rely on external CDNs, cloud APIs, externally hosted fonts or telemetry services during normal operation.

---

## 37. Visual design system

Create a professional black-and-grey monochrome interface.

The interface should resemble a research engineering console rather than a consumer chatbot.

### Color palette

- Primary background: #0A0A0A.
- Secondary background: #121212.
- Panel background: #191919.
- Elevated surface: #222222.
- Hover surface: #2B2B2B.
- Border: #333333.
- Primary text: #E8E8E8.
- Secondary text: #A0A0A0.
- Muted text: #707070.

Use restrained semantic colors only where operationally meaningful:

- Green for successful execution.
- Amber for pending operations or warnings.
- Red for errors.
- Muted blue for active execution or selected traces.

Do not introduce colorful gradients, excessive shadows, decorative illustrations or unnecessary animation.

Use readable monospace typography for:

- JSON payloads.
- State variables.
- Event identifiers.
- Model outputs.
- Logs.
- Timing information.
- Configuration values.

Provide:

- Collapsible navigation.
- Resizable inspector panels.
- Expandable JSON sections.
- Fullscreen graph mode.
- Searchable tables.
- Keyboard navigation.
- Consistent status indicators.
- Accessible contrast and focus states.
- Responsive layouts, optimized primarily for desktop research workflows.

---

## 38. Application navigation

Implement the following primary sections:

1. Overview.
2. Agent Playground.
3. Architecture Explorer.
4. Execution Debugger.
5. State Explorer.
6. Model Playground.
7. Sessions and Replay.
8. Evaluation.
9. Documentation.
10. Settings.

Every section must connect to the actual backend implementation where functionality exists.

Clearly identify unavailable functionality.

Do not populate operational dashboards with fabricated benchmark values or simulated execution results presented as real measurements.

---

## 39. Overview dashboard

Create a dashboard providing the current status of the development platform.

Display:

- Runtime availability.
- Microphone availability.
- SQLite availability.
- LangGraph checkpoint availability.
- Silero VAD status.
- LiveKit turn detector status.
- Gemma endpoint status.
- Verified audio input support.
- Incremental processing support.
- Cache reuse support.
- Configured context provider.
- Active voice sessions.
- Committed turn count.
- Aborted turn count.
- Current inference mode.
- Recent errors.
- Available execution traces.

For each model, display whether its status is:

- Available.
- Unavailable.
- Unsupported.
- Unknown.
- Not configured.

Use measured runtime data only.

Provide a Run Diagnostics action invoking the backend capability checks.

Display the results of actual checks rather than inferring support from a model identifier.

---

## 40. Agent Playground

Create an agent-style conversational interface.

The interface should eventually support full conversation, speech input, assistant responses, tool outcomes and continuous voice calls.

For the current milestone, the implemented output is the committed semantic understanding state.

### 40.1 Input modes

Provide three input modes:

- Typed input.
- Push-to-record microphone input.
- Continuous voice session or call mode.

Also provide prerecorded audio upload and replay for research testing.

All input modes must use the same underlying semantic understanding contract.

Typed input should use an explicitly supported text-input path into the multimodal model or its shared language backbone.

Do not convert typed text into synthetic speech unnecessarily.

Typed input bypasses audio-specific stages such as VAD and acoustic turn detection.

Make this bypass visible in the execution trace.

### 40.2 Text input

Provide:

- Multiline text composer.
- Submit button.
- Keyboard submission.
- New session action.
- Session selection.
- Clear indication of the active thread.
- Current context provider selection.

On submission:

- Invoke the actual understanding pipeline.
- Produce a committed semantic state when valid.
- Display the output.
- Associate it with a request ID.
- Make its execution trace accessible.

Do not generate a conversational answer in the current milestone.

### 40.3 Microphone recording mode

Provide a microphone recording button.

Supported states:

- Idle.
- Requesting microphone permission.
- Recording.
- Speech detected.
- Pause detected.
- Processing.
- Committed.
- Failed.

Provide:

- Start recording.
- Stop recording.
- Cancel recording.
- Recording duration.
- Live waveform or level visualization.
- Current VAD probability.
- Speech activity indicator.
- Current turn lifecycle.

Capture browser audio using a suitable Web Audio API implementation, preferably AudioWorklet where supported.

Transmit ordered PCM frames or another explicitly supported audio representation to the backend.

Do not assume the browser microphone operates at 16 kHz.

Resample explicitly to the model-required sample rate.

Preserve sequence numbers and timestamps.

Do not pass MediaRecorder-compressed blobs directly to PCM-only model adapters.

Support microphone permission failures gracefully.

Document browser secure-context requirements, including localhost behavior and HTTPS requirements for remote frontend access.

Manual Stop Recording should be represented as an explicit input-boundary action, distinguishable from automatic turn completion.

### 40.4 Continuous call mode

Provide a dedicated Call button and continuous voice-session interface.

The UI should contain:

- Start call.
- End call.
- Mute microphone.
- Unmute microphone.
- Call duration.
- Microphone level.
- Speech activity indicator.
- Turn completion status.
- Connection status.
- Current session ID.

Implement continuous listening and multi-turn audio perception where supported.

Keep the audio connection open between accepted turns.

After a turn is committed, continue listening for the next user turn.

Display each committed understanding as a separate turn in the session.

Do not fabricate assistant audio.

Since dialogue generation, TTS and playback are outside this milestone:

- Display assistant speech as unavailable.
- Disable unsupported audio-output controls.
- Clearly label the call interface as perception-only.
- Allow real continuous microphone input.
- Allow testing multiple successive turns.

Do not label this as an operational full-duplex conversational agent.

Add a separate, clearly identified simulated playback-active control for testing barge-in events.

### 40.5 Understanding display

Each processed turn should display:

- User input mode.
- Audio duration, where applicable.
- Optional transcript.
- Speech act.
- Intent.
- Objectives.
- Entities.
- Parameters.
- Constraints.
- Dependencies.
- Corrections.
- Ambiguities.
- Context version.
- Model identifier.
- Commitment status.
- End-to-commit latency.
- Request ID.
- Turn ID.

Provide both:

- A readable structured summary.
- An expandable raw JSON representation.

Provide actions to:

- Copy JSON.
- View execution trace.
- Inspect committed state.
- Open the corresponding architecture path.
- Replay the request where replay data is available.

If raw audio was not retained, do not offer a misleading audio replay action.

---

## 41. Interactive Architecture Explorer

This is a central requirement of the platform.

Implement interactive graph visualization with hierarchical navigation.

Do not provide only static Mermaid diagrams.

### 41.1 Graph level 1: System architecture

Display the complete proposed high-level voice agent architecture.

Include:

- Microphone input.
- Audio Perception and Semantic Understanding.
- Workflow Selector.
- Stateful Task Graph.
- Schema and Permission Engine.
- Tool Execution.
- Dialogue Generation.
- Reply Coordinator.
- Speech Generation.
- Playback.
- Context Recorder.
- Context Builder.
- Context Storage.
- Task and Job Storage.
- Independent Reminder Worker.
- Interruption event interfaces.

Show actual architectural relationships.

Distinguish:

- Data flow.
- Control flow.
- Context retrieval.
- Persistence.
- Event publication.
- Optional model-state reuse.
- Future dependencies.

Each module must have an implementation status:

- Implemented.
- Partially implemented.
- Interface only.
- Planned.
- Unavailable.

Clicking a module must navigate into that module's detailed architecture.

Future modules may have conceptual diagrams, but must be clearly marked as conceptual.

### 41.2 Graph level 2: Module architecture

When the user selects Module 1, display its internal components.

Include:

- Microphone acquisition.
- Audio preprocessing.
- Resampling.
- Audio ring buffer.
- Active-turn buffer.
- Silero VAD.
- Audio stream controller.
- LiveKit turn detector.
- Audio-language model adapter.
- Audio encoder, where exposed by the runtime.
- Multimodal prefill, where supported.
- Neural context management.
- Context provider.
- Voice controller.
- Finalization barrier.
- Semantic understanding generation.
- Schema validation.
- Turn commitment.
- SQLite persistence.
- Event outbox.
- Interruption interface.
- Downstream publication interface.

Represent supported and unsupported model-runtime features accurately.

For example, if incremental prefill is unavailable, show that path as inactive or unsupported.

Do not imply that internal model tensors or hidden representations are observable if the serving runtime does not expose them.

### 41.3 Graph level 3: Actual LangGraph execution graph

Provide a separate visualization of the actual implemented LangGraph `StateGraph`.

Generate this graph from the compiled graph or an exported representation of the real graph definition.

Do not independently hardcode a second graph that can silently diverge from the implemented backend.

Show:

- Start node.
- End node.
- Actual graph nodes.
- Conditional edges.
- State transition labels.
- Error-handling edges.
- Retry paths.
- Commitment paths.
- Invalidation paths.
- Relevant external worker boundaries.

The conceptual module architecture and actual LangGraph graph must remain distinguishable.

A real-time audio component outside LangGraph must not be represented as a LangGraph node merely for visualization convenience.

### 41.4 Navigation

Provide:

- Breadcrumbs.
- Zoom.
- Pan.
- Fit to screen.
- Fullscreen mode.
- Mini-map.
- Node search.
- Module filtering.
- Edge filtering.
- Back navigation.
- Expand and collapse subgraphs.

Example navigation:

System Architecture → Module 1 → Semantic Understanding → Node Inspector.

### 41.5 Graph metadata registry

Implement a versioned architecture registry.

Each component should contain:

- Stable component ID.
- Module ID.
- Display name.
- Description.
- Implementation status.
- Component category.
- Input contracts.
- Output contracts.
- State ownership.
- Dependencies.
- Source-code references.
- Documentation references.
- Associated LangGraph node IDs, if applicable.
- Associated model identifiers.

Use stable IDs to correlate architecture components with actual execution spans.

Do not assume every conceptual component corresponds to exactly one LangGraph node.

Validate registry references in automated tests.

---

## 42. Interactive Node Inspector

Clicking an architecture component or executable graph node must open a detailed inspector.

The inspector should support both static component documentation and request-specific execution information.

### 42.1 General information

Display:

- Component or node name.
- Stable ID.
- Parent module.
- Responsibility.
- Implementation status.
- Input schema.
- Output schema.
- State read permissions.
- State mutation responsibility.
- Dependencies.
- Model or runtime used.
- Source-code reference.
- Associated documentation.

### 42.2 Execution information

When a request or execution trace is selected, display:

- Execution status.
- Invocation count.
- Start timestamp.
- End timestamp.
- Duration.
- Input payload.
- Output payload.
- Selected outgoing edge.
- Conditional decision result.
- Model identifier.
- Model response.
- Validation outcome.
- Error information.
- Retry count.

Support multiple invocations of the same node within one trace.

Allow selecting a specific invocation.

Do not overwrite historical node outputs with the most recent invocation.

### 42.3 State inspection

For each actual state-mutating operation, display:

- State before execution.
- State after execution.
- Added fields.
- Removed fields.
- Modified fields.
- Previous state version.
- Resulting state version.
- Mutation owner.
- Source event.
- Reason for mutation.

Use JSON diff visualization.

Highlight changes rather than showing two large unstructured JSON documents.

Distinguish actual persistent mutations from proposed, provisional or discarded state.

### 42.4 Model inspection

For model-backed components, show available information including:

- Model identifier.
- Runtime.
- Input metadata.
- Model parameters.
- Structured response.
- Raw permitted model output.
- Inference duration.
- Error status.
- Cancellation status.
- Cache reuse status.
- Input audio duration.
- Audio sample rate.
- Output confidence where meaningful.

Do not expose private model chain-of-thought or hidden reasoning.

Show observable intermediate model outputs, structured decisions and supported telemetry.

Do not invent hidden-state or token-level information when the backend does not expose it.

---

## 43. Real-Time Execution Debugger

Create a dedicated debugger for observing how an individual input is processed.

The debugger should support:

- Live execution.
- Historical execution.
- Deterministic replay.
- Node-by-node inspection.
- Event-by-event inspection.
- State mutation inspection.

The debugger must be driven by real backend telemetry.

### 43.1 Debugger layout

Use a resizable three-panel layout.

#### Left panel: Execution graph

Display the selected LangGraph execution graph or module architecture overlay.

Highlight:

- Nodes already executed.
- Currently running nodes.
- Nodes not executed.
- Failed nodes.
- Skipped nodes.
- Retried nodes.
- Invalidated nodes.
- Selected conditional edges.

#### Center panel: Event timeline

Display a chronological sequence of actual recorded events.

Example events:

- SESSION_STARTED
- SPEECH_STARTED
- PAUSE_CANDIDATE
- TURN_INCOMPLETE
- SPEECH_RESUMED
- END_OF_TURN_DETECTED
- AUDIO_FINALIZATION_REQUESTED
- PREFILL_COMPLETE
- FINAL_UNDERSTANDING_REQUESTED
- UNDERSTANDING_FINALIZED
- TURN_COMMITTED

Each event should show:

- Relative timestamp.
- Source component.
- Turn revision.
- State version.
- Execution status.
- Duration, where relevant.
- Correlation and causation identifiers.

#### Right panel: Inspector

Display the selected event or node's:

- Input.
- Output.
- State before.
- State after.
- State diff.
- Model response.
- Validation results.
- Error details.
- Source-code references.

### 43.2 Live execution

Provide a Start Debug Session action.

Allow the user to submit typed input, record audio or upload prerecorded audio.

While processing:

- Stream observable component outputs.
- Update graph status.
- Update event timeline.
- Update state transitions.
- Display model inference progress where available.
- Display pending inference operations.
- Display revision invalidation events.
- Display errors immediately.

Do not block real-time audio processing while the debugger renders events.

### 43.3 Timeline navigation

Provide:

- Pause visualization.
- Resume visualization.
- Previous event.
- Next event.
- Jump to selected event.
- Jump to first failure.
- Jump to commitment.
- Filter by component.
- Filter by event type.
- Filter by state mutation.
- Filter by turn revision.
- Filter by model.

Pausing visualization must not pause the actual audio runtime.

If actual execution stepping is supported, restrict it to controlled replay or mock execution modes.

Do not arbitrarily pause live microphone acquisition or external model sessions.

### 43.4 Execution replay

Support two distinct replay modes.

#### Trace playback

Replay previously captured events without rerunning models.

Use recorded data to reconstruct the historical execution visualization.

Label this as recorded trace playback.

#### Execution re-run

Reprocess a retained audio or text input through the current implementation.

Assign a new request ID and trace ID.

Allow comparison against the original execution.

Clearly identify changes in model versions, configuration and context fixtures.

Never represent newly generated model outputs as the original recorded outputs.

---

## 44. Observability and trace architecture

Implement a common observability layer used by the audio runtime, model adapters and LangGraph nodes.

Do not make the frontend infer execution behavior from textual logs.

### 44.1 Trace envelope

Use a typed trace event or span contract containing:

- trace_id
- span_id
- parent_span_id
- event_id
- correlation_id
- causation_id
- component_id
- graph_node_id
- module_id
- session_id
- thread_id
- turn_id
- turn_revision
- request_id
- invocation_index
- producer_id
- producer_sequence
- monotonic_start
- monotonic_end
- optional_wall_clock_timestamp
- execution_status
- input_reference
- output_reference
- state_version_before
- state_version_after
- state_diff
- error_metadata

Attach additional typed metadata appropriate to each component.

Do not require state-before and state-after fields for components that do not own or mutate graph state.

### 44.2 Trace hierarchy

Support:

- Session-level traces.
- Turn-level traces.
- Graph invocation spans.
- Node execution spans.
- Model inference spans.
- Persistence spans.
- Validation spans.
- Context provider spans.

Represent concurrent activities as concurrent spans.

Do not force all asynchronous operations into an artificial sequential timeline.

### 44.3 State snapshots

Capture serializable state snapshots at meaningful mutation boundaries.

Use:

- Periodic bounded snapshots.
- State mutation diffs.
- Stable state versions.
- Trace references to snapshots.

Do not persist complete graph state for every PCM frame.

Do not serialize tensors, raw buffers or model caches.

### 44.4 Model telemetry

Expose permitted observable information for:

#### Silero VAD

- Speech probability.
- Frame boundaries.
- Speech activity.
- Onset and offset decisions.
- Inference latency.

#### LiveKit turn detector

- Completion probability.
- Input window metadata.
- Candidate boundary.
- Turn revision.
- Prediction status.
- Inference latency.
- Accepted or rejected decision.

#### Gemma audio-language model

- Request ID.
- Input modality.
- Audio duration.
- Context snapshot version.
- Prompt template version.
- Inference mode.
- Structured understanding.
- Validation status.
- Response latency.
- Available token usage.
- Cache capability and validity.
- Cancellation status.

Do not fabricate token usage or cache statistics.

### 44.5 Telemetry sampling

High-frequency audio telemetry should be sampled, aggregated or throttled for UI rendering.

Preserve the meaningful events required for deterministic state reconstruction.

Never silently discard commitment, failure or state mutation events.

Use bounded observability queues.

Ensure debug mode does not significantly interfere with microphone capture.

Measure and document observability overhead.

---

## 45. State Explorer

Create a dedicated state-inspection interface.

Provide separate sections for:

### Voice-session state

Display:

- Session identity.
- Active turn.
- Lifecycle status.
- Turn revision.
- Speech activity.
- Endpoint candidates.
- Audio watermarks.
- In-flight inference operations.
- Response epoch.

### LangGraph state

Display:

- Current checkpoint.
- Checkpoint history.
- State versions.
- Graph thread identity.
- Typed fields.
- State mutation history.

### Semantic understanding state

Display:

- Provisional understanding.
- Final understanding.
- Committed understanding.
- Corrections.
- Ambiguities.
- Context references.

### Neural runtime state

Display only supported metadata:

- Model session identity.
- Runtime generation.
- Cache handle validity.
- Context version.
- Encoder capability.
- Incremental processing capability.

Do not expose or serialize entire GPU caches.

### Context state

Display:

- Context provider type.
- Conversation history.
- Thread state.
- Active tasks.
- Pending approvals.
- User preferences.
- Personal memory.
- Context version.

For EmptyContextProvider, explicitly show that these sections are empty.

Do not imply that the Context Manager has been implemented.

Support switching to controlled fixture contexts for testing.

### Persistent storage

Expose read-only inspection of approved application records:

- Committed turns.
- Processed events.
- Event outbox.
- State-transition traces.
- Checkpoint metadata.

Do not provide unrestricted SQL execution or arbitrary filesystem access through the UI.

Every displayed state category must identify:

- Authoritative owner.
- Lifecycle.
- Persistence behavior.
- Mutation responsibility.
- Associated documentation.

---

## 46. Model Playground

Create a dedicated research interface for independently testing the configured models.

This page must allow the user to interact with individual model adapters without requiring a complete agent turn.

### 46.1 Silero VAD playground

Provide:

- Microphone input.
- Audio upload.
- Recorded-audio replay.
- Audio waveform.
- Speech probability plotted over time.
- Speech onset markers.
- Speech offset markers.
- Detected speech segments.
- Inference latency.
- Configurable thresholds.
- Minimum speech duration.
- Silence hangover.

Allow changing experimental parameters without silently changing the global runtime configuration.

Provide an explicit Apply Configuration action when supported.

### 46.2 LiveKit turn detector playground

Provide:

- Audio recording and upload.
- Candidate audio windows.
- Turn completion probability.
- Probability plotted over time.
- Endpoint threshold.
- Candidate pause boundaries.
- Predicted complete or incomplete status.
- Inference latency.

Allow testing long pauses, unfinished sentences and self-corrections.

Distinguish raw model predictions from the final voice-controller decision.

### 46.3 Gemma audio-language understanding playground

Provide:

- Text input.
- Audio input.
- Audio recording.
- Optional controlled context fixture.
- Configurable semantic understanding prompt.
- Structured output schema display.
- Raw permitted model output.
- Parsed semantic output.
- Validation result.
- Inference latency.
- Verified model capabilities.
- Available runtime metadata.

Allow comparing model output with and without fixture context.

Allow testing different prompt templates using isolated inference sessions.

Do not let playground inference modify the live agent session or contaminate its KV cache.

Direct model playground outputs must remain separate from committed agent turns unless explicitly submitted through the normal graph.

### 46.4 Model comparison

Design the interface so additional model adapters can be registered later.

Provide an extensible model registry.

Where multiple compatible models are configured, allow comparing the same input across them.

Display only actual inference results.

Do not download or configure additional models automatically.

---

## 47. Sessions and Replay

Create a searchable session browser.

Display:

- Session ID.
- Thread ID.
- Creation timestamp.
- Last activity.
- Number of turns.
- Commitment outcomes.
- Model configuration.
- Context provider.
- Runtime generation.
- Available traces.

Allow selecting a session and inspecting individual turns.

Provide:

- Committed understanding.
- Event history.
- State history.
- Associated graph execution.
- Model outputs.
- Errors.
- Relevant latency metrics.

Support replay of retained inputs.

Raw audio retention remains disabled by default.

For retained evaluation audio, allow listening to the original recording.

Do not provide audio playback for recordings that were never persisted.

Allow exporting approved traces and semantic records as JSON or JSONL.

Provide CSV export for tabular evaluation results.

Apply privacy and redaction policies to exports.

---

## 48. Evaluation dashboard

Create an evaluation interface integrated with the existing ATF framework.

Display separate evaluation dimensions.

### Perception evaluation

- VAD performance.
- False speech onset.
- Premature endpoints.
- Missed endpoints.
- Endpoint decision latency.
- Long-pause handling.

### Understanding evaluation

- Speech-act accuracy.
- Intent accuracy.
- Objective extraction accuracy.
- Slot accuracy.
- Correction accuracy.
- Dependency extraction accuracy.
- Reference interpretation.
- Ambiguity detection.

### Trajectory evaluation

- Valid graph traversal.
- Invalid edge selection.
- State mutation correctness.
- Stale-result rejection.
- Commitment validity.
- Duplicate commitment prevention.

### Reliability evaluation

- Model failures.
- Timeouts.
- Aborted turns.
- Restart recovery.
- Event deduplication.
- Outbox retries.

### Performance

- p50 and p95 latency.
- Component-level latency breakdown.
- End-of-speech to commitment.
- Inference latency distribution.
- Debug instrumentation overhead.

Provide:

- Evaluation-run selector.
- Model-version selector.
- Dataset selector.
- Test-case filters.
- Pass/fail filters.
- Drill-down to individual failures.
- Links to execution traces.
- Exportable results.

Keep deterministic mock tests separate from actual model evaluations.

Do not display simulated accuracy as benchmark accuracy.

If no evaluation has been executed, display a clear empty state.

---

## 49. Documentation Center

Implement a searchable documentation section inside the application.

Documentation must be part of the actual repository and version-controlled.

Do not make the UI documentation an independent duplicated source that can become inconsistent with the implementation.

Support rendering repository Markdown and architecture diagrams.

Create the following documents.

### System Architecture

Describe:

- Complete proposed high-level architecture.
- Implemented versus future modules.
- Data flow.
- Control flow.
- Context flow.
- Persistence relationships.
- Module dependencies.

### Module 1 Architecture

Describe:

- Internal audio pipeline.
- VAD.
- Turn completion.
- Multimodal understanding.
- Finalization barrier.
- Structured semantic state.
- LangGraph orchestration.
- Event publication.
- Interruption interface.

### State Ownership

Explicitly document every state category.

For each category, specify:

- State name.
- Authoritative owner.
- Allowed readers.
- Allowed writers.
- Mutation mechanism.
- Persistence location.
- Lifecycle.
- Invalidation rules.
- Recovery behavior.

Include a state ownership matrix.

Do not leave ownership implicit.

### State Contracts

Document:

- LangGraph state schema.
- SemanticUnderstandingState.
- CommittedUnderstandingState.
- ModelContext.
- ModelCapabilities.
- NeuralContextReference.
- EventEnvelope.
- TraceEvent.
- StateMutation.

Generate schema documentation from Pydantic or equivalent typed definitions where practical.

### LangGraph Execution

Document:

- Actual nodes.
- Conditional edges.
- Transition rules.
- Reducers.
- Graph state.
- Checkpoint behavior.
- Asynchronous worker interactions.
- Error paths.
- Invalidation paths.

### Model Interfaces

Document:

- Actual model identifiers.
- Serving protocols.
- Installed versions.
- Input formats.
- Output formats.
- Verified capabilities.
- Unsupported capabilities.
- Model limitations.
- Cancellation behavior.
- Streaming behavior.

### Context Management

Document:

- EmptyContextProvider.
- FixtureContextProvider.
- Context snapshot semantics.
- Context versioning.
- Future Context Recorder.
- Future Context Builder.
- Future context storage.
- Authority boundaries.

### Storage and Recovery

Document:

- SQLite schema.
- LangGraph checkpoints.
- Committed-turn uniqueness.
- Transactional outbox.
- Event deduplication.
- Restart behavior.
- Runtime cache invalidation.
- Raw audio retention.

### Concurrency

Document:

- Audio callbacks.
- Asynchronous queues.
- Event ordering.
- Worker scheduling.
- Session isolation.
- Inference cancellation.
- Revision invalidation.
- Commitment races.

### Debugging and Observability

Document:

- Trace schema.
- Node instrumentation.
- State snapshots.
- State diffs.
- Event correlation.
- Replay behavior.
- Telemetry sampling.
- Debug limitations.

### API Reference

Expose FastAPI-generated OpenAPI documentation.

Provide REST and WebSocket protocol descriptions.

### Evaluation

Document:

- Metrics.
- Test fixtures.
- ATF dimensions.
- Actual measured results.
- Known limitations.
- Reproduction instructions.

### Development Guide

Document:

- Installation.
- Local model configuration.
- Starting the backend.
- Starting the frontend.
- Running the complete application.
- Testing.
- Offline operation.
- Troubleshooting.

### Architecture Decision Records

Maintain ADRs for consequential design decisions, including:

- Direct audio understanding instead of a separate ASR cascade.
- LangGraph event-level orchestration.
- Real-time audio processing outside LangGraph.
- SQLite selection.
- Context Manager deferral.
- Model capability discovery.
- Complete-turn versus incremental inference.
- Revision-based concurrency.
- Transactional outbox.
- Context ownership.
- Observability design.

Each ADR should include:

- Decision.
- Context.
- Alternatives considered.
- Rationale.
- Consequences.
- Current status.

### Source references

Where relevant, cite official documentation, model repositories, model cards and internal implementation files.

Clearly distinguish:

- External technical references.
- Proposed design decisions.
- Verified implementation behavior.
- Experimental findings.

Provide clickable links from architecture nodes to their relevant documentation sections and source-code references.

Do not fabricate references or claim that proposed components are implemented.

---

## 50. Settings

Provide configurable application settings.

Include:

### Models

- Configured model identifiers.
- Local inference endpoints.
- Runtime protocols.
- Inference timeouts.
- Structured generation settings.
- Inference mode.

### Audio

- Input device.
- Sample rate.
- Frame size.
- Pre-roll.
- Buffer limits.
- Maximum turn duration.

### VAD

- Speech onset threshold.
- Speech offset threshold.
- Minimum onset duration.
- Silence hangover.

### Turn detection

- Completion threshold.
- Minimum pause.
- Re-evaluation interval.
- Extended-pause policy.

### Context

- Empty provider.
- Fixture provider.
- Selected context fixture.
- Context snapshot policy.

### Storage

- Retention settings.
- Trace retention.
- Raw audio retention.
- Evaluation retention.

### Debugging

- Trace verbosity.
- Telemetry sampling.
- State snapshot behavior.
- Sensitive-field redaction.

Validate all settings on the backend.

Do not allow arbitrary executable configuration or unsupported model commands.

Distinguish:

- Changes that apply immediately.
- Changes that require a session reset.
- Changes that require a runtime restart.

Version configuration snapshots so every execution can be associated with the configuration actually used.

Do not silently alter the configuration of an in-flight inference request.

---

## 51. Backend API architecture

Expose typed APIs supporting the frontend.

Suggested REST endpoints:

    GET  /api/v1/health
    GET  /api/v1/capabilities

    GET  /api/v1/models
    POST /api/v1/models/diagnostics
    POST /api/v1/playground/vad
    POST /api/v1/playground/turn-detection
    POST /api/v1/playground/understanding

    GET  /api/v1/architecture
    GET  /api/v1/architecture/modules
    GET  /api/v1/architecture/modules/{module_id}
    GET  /api/v1/architecture/components/{component_id}
    GET  /api/v1/graphs/{graph_id}

    POST /api/v1/sessions
    GET  /api/v1/sessions
    GET  /api/v1/sessions/{session_id}
    POST /api/v1/sessions/{session_id}/input/text
    POST /api/v1/sessions/{session_id}/input/audio
    POST /api/v1/sessions/{session_id}/stop
    GET  /api/v1/sessions/{session_id}/turns

    GET  /api/v1/turns/{turn_id}
    GET  /api/v1/turns/{turn_id}/state
    GET  /api/v1/turns/{turn_id}/trace

    GET  /api/v1/traces/{trace_id}
    GET  /api/v1/traces/{trace_id}/events
    GET  /api/v1/traces/{trace_id}/spans
    GET  /api/v1/traces/{trace_id}/state-versions

    POST /api/v1/replay
    GET  /api/v1/evaluations
    POST /api/v1/evaluations

    GET  /api/v1/context/fixtures
    GET  /api/v1/documentation
    GET  /api/v1/documentation/{document_id}

    GET  /api/v1/settings
    PATCH /api/v1/settings

These are suggested endpoints. Adapt them to the actual implementation while preserving the functional requirements.

Use typed request and response contracts.

Generate OpenAPI schemas.

Where practical, generate frontend TypeScript contracts from backend API schemas.

Avoid maintaining incompatible duplicate schema definitions.

### WebSocket interfaces

Provide bidirectional real-time interfaces for:

- Browser audio streaming.
- Voice session control.
- Perception telemetry.
- Graph execution events.
- Model inference events.
- State mutations.
- Committed understanding.
- Interruption events.
- Runtime status.

Consider separate audio-ingestion and telemetry channels if debug traffic could interfere with audio delivery.

Define message types, versioning, sequence numbers and error responses.

Support reconnection and state resynchronization.

On reconnect:

- Obtain the current authoritative session snapshot.
- Resume trace delivery from the last known sequence where available.
- Detect gaps.
- Do not apply duplicate state updates.

Closing the browser must not cause accidental commitment or task execution.

Define how microphone disconnects terminate or abort incomplete audio turns.

---

## 52. Frontend state management

Separate frontend state into:

- UI navigation state.
- Current selected session.
- Selected trace.
- Selected graph component.
- Selected node invocation.
- Live telemetry state.
- Historical server data.
- Local configuration drafts.

The backend remains authoritative for agent state.

The frontend must not independently calculate or mutate the actual LangGraph lifecycle.

Do not treat locally cached frontend objects as authoritative task or semantic state.

Apply backend state versions and event ordering rules.

Discard stale frontend updates.

Throttle high-frequency waveform and probability updates.

Use efficient rendering for large event timelines.

Do not render the entire graph and trace history again for every audio frame.

---

## 53. Repository extension

Extend the previous repository structure approximately as follows:

    voice_agent/
        backend/
            api/
                app.py
                routes/
                    health.py
                    models.py
                    sessions.py
                    architecture.py
                    traces.py
                    state.py
                    replay.py
                    evaluation.py
                    documentation.py
                    settings.py
                websocket/
                    audio.py
                    telemetry.py
                    protocol.py

        frontend/
            package.json
            vite.config.ts
            src/
                app/
                pages/
                    Overview.tsx
                    Playground.tsx
                    Architecture.tsx
                    Debugger.tsx
                    StateExplorer.tsx
                    ModelPlayground.tsx
                    Sessions.tsx
                    Evaluation.tsx
                    Documentation.tsx
                    Settings.tsx
                components/
                    audio/
                    graphs/
                    inspectors/
                    timeline/
                    state/
                    models/
                    evaluation/
                    documentation/
                api/
                hooks/
                stores/
                types/
                styles/

        src/voice_agent/
            observability/
                schemas.py
                tracer.py
                spans.py
                state_diff.py
                event_stream.py
                redaction.py

            architecture/
                registry.py
                schemas.py
                graph_export.py

        docs/
            system-architecture.md
            module-01-architecture.md
            state-ownership.md
            state-contracts.md
            langgraph-execution.md
            model-interfaces.md
            context-management.md
            storage-and-recovery.md
            concurrency.md
            debugging-and-observability.md
            api-reference.md
            evaluation.md
            development-guide.md
            adr/

Reuse the previously implemented core Python package.

Do not move working modules unnecessarily.

Do not maintain separate orchestration implementations for CLI and web access.

---

## 54. UI security and privacy

The application is a local development platform.

Default to binding the backend to loopback.

Allow private-network access only through explicit configuration.

When remote access is enabled, require appropriate access protection and document HTTPS requirements.

Restrict browser origins appropriately.

Do not expose arbitrary filesystem paths, shell commands, Python execution, SQL execution or internal server credentials through the UI.

Validate audio uploads, size limits, duration limits and supported formats.

Do not expose sensitive headers or authorization tokens in model inspectors.

Apply redaction to:

- Logs.
- State inspection.
- Model request metadata.
- Trace exports.
- Persistent event records.

Provide controlled debug modes for inspecting sensitive payloads locally, with explicit warnings and retention settings.

Do not persist raw audio by default.

Do not expose private model reasoning.

---

## 55. UI testing

Implement automated tests for core frontend and backend integration.

Use suitable unit testing tools and Playwright or an equivalent end-to-end framework.

Required scenarios:

1. Open the overview and display actual model capability status.
2. Navigate from the system architecture to Module 1.
3. Select a module component and inspect its documentation.
4. Display the actual LangGraph graph.
5. Submit typed input.
6. Display committed semantic understanding.
7. Open the corresponding execution trace.
8. Inspect node inputs and outputs.
9. Inspect state-before and state-after values.
10. Display actual state mutations.
11. Observe model execution spans.
12. Replay historical trace events.
13. Replay a retained audio fixture as a new execution.
14. Test microphone permission failure.
15. Start and stop continuous voice-session mode.
16. Process multiple turns in one voice session.
17. Simulate a playback-active state and observe barge-in.
18. Reconnect a disconnected telemetry channel.
19. Reject duplicate or stale frontend updates.
20. Switch between empty and fixture contexts.
21. Test Silero independently.
22. Test LiveKit independently.
23. Test Gemma independently.
24. Verify that model playground tests do not mutate live agent state.
25. Inspect persistent committed-turn records.
26. Open documentation from a graph node.
27. Display unavailable future modules correctly.
28. Export an approved execution trace.
29. Verify that raw audio is not retained by default.
30. Verify that unavailable playback controls are not misleadingly enabled.

Use deterministic backend fixtures for repeatable browser tests.

Execute real-model integration tests separately where local endpoints are available.

---

## 56. UI implementation order

Implement in the following sequence:

1. Inspect the existing backend and repository.
2. Establish typed API contracts.
3. Implement trace and observability infrastructure.
4. Instrument actual LangGraph nodes and model adapters.
5. Implement architecture metadata registry.
6. Export the actual LangGraph graph.
7. Implement FastAPI REST endpoints.
8. Implement WebSocket audio and telemetry interfaces.
9. Create the monochrome frontend shell.
10. Implement Overview.
11. Implement Agent Playground with typed input.
12. Implement microphone recording.
13. Implement continuous voice-session mode.
14. Implement Architecture Explorer.
15. Implement Node Inspector.
16. Implement Execution Debugger.
17. Implement State Explorer.
18. Implement Model Playground.
19. Implement Sessions and Replay.
20. Implement Evaluation.
21. Implement Documentation Center.
22. Implement Settings.
23. Add privacy and redaction controls.
24. Run frontend and backend integration tests.
25. Run actual local model smoke tests.
26. Document implementation status.

Prioritize functional observability over decorative UI elements.

---

## 57. UI definition of done

The UI milestone is complete when:

- The application can be started locally.
- The interface uses a consistent black-and-grey theme.
- Users can submit typed input.
- Users can record microphone input.
- Users can start and end continuous voice sessions.
- Actual committed semantic understanding is displayed.
- The complete high-level architecture is navigable.
- Users can drill down into module components.
- The actual LangGraph execution graph is available.
- Graph nodes can be inspected.
- Node inputs and outputs are visible.
- Model results are visible where available.
- State mutations are visible.
- State versions can be compared.
- Real-time execution traces are displayed.
- Historical executions can be inspected.
- Retained inputs can be replayed.
- Individual models can be tested.
- Evaluation results can be inspected.
- State ownership is explicitly documented.
- Future modules are clearly distinguished from implemented components.
- Unsupported model functionality is clearly identified.
- The UI does not fabricate assistant responses or audio.
- The UI does not claim actual TTS or full-duplex conversational support.
- The frontend and CLI use the same backend orchestration logic.
- Tests have been executed and actual outcomes documented.

The final deliverable should function as a research-oriented development studio for building, inspecting, debugging and evaluating the voice agent module by module.

Provide a final implementation report, screenshots of the actual implemented interface where available, startup instructions, documentation links, test results and a list of known limitations.

Do not stop after generating frontend mockups. Implement functional frontend-to-backend integration.