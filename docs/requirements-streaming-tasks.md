# Project: Local Real-Time Voice Agent Development Studio

## Milestone: Streaming Understanding, Capability Selection, Task Orchestration and Conversational Engagement

## 1. Objective

Extend the existing local voice-agent project into an independently testable end-to-end research demonstration.

The system must continuously process incoming user audio, generate evolving semantic understanding states, determine whether the user's intent corresponds to an available capability, create or retrieve appropriate tasks, manage task lifecycle state, retrieve verified results and generate natural conversational text responses.

Use LangGraph for stateful agent orchestration.

The actual enterprise capability catalogue will be provided later. Therefore, implement the current audio-language-model research question-answering demonstration as a completely isolated, replaceable domain plugin.

Do not permanently embed the demonstration's domain-specific logic into the core audio-understanding, task-management or response-generation infrastructure.

The entire system must be observable and configurable through the existing black-and-grey Voice Agent Development Studio.

Inspect the existing repository before implementation. Extend working components rather than unnecessarily replacing them.

Implement the actual code, frontend, backend, storage, tests and documentation. Do not stop after producing an architecture proposal.

---

## 2. High-level architecture

Preserve the following logical architecture:

### Module 1: Streaming Multimodal Perception and Semantic Understanding

Responsibilities:

- Audio capture.
- Audio preprocessing.
- Speech activity detection.
- Conversational turn completion.
- Streaming or complete-turn multimodal understanding.
- Provisional semantic states.
- Intent and domain relevance.
- Final semantic understanding.
- Turn commitment.
- Interruption events.

### Module 2: Capability Selection and Stateful Task Orchestration

Responsibilities:

- Consume provisional and committed understanding states.
- Maintain provisional capability candidates.
- Select supported capabilities.
- Identify unsupported requests.
- Construct task proposals.
- Retrieve existing task state where appropriate.
- Persist new committed tasks.
- Dispatch registered handlers.
- Validate execution results.
- Publish verified response states.

### Module 3: Text Response Generation and Conversational Engagement

Responsibilities:

- Maintain natural conversational engagement.
- Generate permitted provisional acknowledgments.
- Compose answers using verified task results.
- Respond to ordinary conversation.
- Ask clarifying questions.
- Politely handle unsupported requests.
- Stream text responses to the UI.
- Expose response content to future speech-generation modules.

### Cross-cutting infrastructure

- LangGraph.
- Redis.
- SQLite.
- Event infrastructure.
- Model registry.
- Capability registry.
- Prompt registry.
- Context-provider interfaces.
- Observability and trace infrastructure.
- Interactive development studio.

### Future modules

- Full Context Manager.
- Personal memory management.
- General enterprise task execution.
- Complex workflow planning.
- External tools.
- Talker.
- TTS.
- Actual speech playback.
- Native full-duplex conversational output.

Do not implement these future capabilities merely to make the demonstration appear complete.

---

## 3. Model configuration

Reuse the locally hosted models.

| Role | Model |
|---|---|
| Voice activity detection | Silero VAD v6 |
| Turn completion | LiveKit Turn Detector v1.1-mini |
| Direct audio understanding | Existing configured audio-language model |
| Main text language model | Google Gemma 4 E2B IT, or the user's configured efficient 2B Gemma endpoint |
| Orchestration | LangGraph |

The main text model must receive text or structured semantic representations only.

Do not send audio directly to the main text-response adapter.

Preserve the existing audio-language model for Module 1.

The direct audio-understanding pipeline must not be silently converted into ASR followed by another LLM.

The Gemma text model may be used for:

- Conversational response generation.
- Provisional engagement.
- Grounded answer composition.
- Clarification generation.
- Optional capability-candidate disambiguation.
- Typed-input semantic understanding.

Do not require Gemma text inference for every incoming audio frame or every provisional understanding revision.

### Capability verification

Inspect the actual local model endpoints and their serving protocols.

Verify:

- Model identity.
- Input modalities.
- Audio request format.
- Text generation support.
- Streaming response support.
- Structured output support.
- Incremental audio input support.
- Persistent inference sessions.
- Cache access and reuse.
- Cancellation support.
- Context limits.

Do not claim support based solely on the model's name.

Keep verified, unsupported and unknown capabilities separate.

Do not automatically download replacement models or fall back to cloud inference.

---

## 4. Architectural isolation

The project must contain three distinct layers.

### Generic agent infrastructure

Contains:

- Understanding contracts.
- Capability interfaces.
- Capability registry.
- Request selection.
- Task lifecycle management.
- Generic persistence.
- Event dispatch.
- Response-state contracts.
- Prompt registry.
- Context interfaces.
- Observability.

### Demo-specific implementation

Contains:

- Audio-LLM research knowledge catalogue.
- Question matching.
- Research-domain capability definitions.
- Research-specific prompt fragments.
- Answer retrieval.
- Paper-reference retrieval.
- Demo configuration.
- Demo evaluation fixtures.

### Presentation layer

Contains:

- Agent Playground.
- Architecture Explorer.
- Execution Debugger.
- Redis Explorer.
- SQLite Inspector.
- Task Manager.
- Capability Registry.
- Knowledge Catalogue.
- Prompt Studio.
- Model Playground.
- Documentation.

The generic infrastructure must not directly import demo-specific implementations.

Register the demo using dependency injection and a versioned capability manifest.

The system must remain functional when the entire research demonstration plugin is disabled.

When the demo is disabled, ordinary conversation should continue through the text-response module.

---

## 5. Input knowledge catalogue

The user will provide the file:

    audio_llm_demo_qa_catalogue.json

Use this file as the authoritative seed input for the demonstration.

Do not regenerate its questions and answers using an LLM.

Do not silently substitute other research papers.

Preserve the supplied source references and review-status metadata.

The supplied JSON contains:

- schema_version
- catalogue_id
- catalogue_version
- scope
- review_status
- sources
- entries

The `sources` object maps source identifiers to paper metadata.

The `entries` object maps stable knowledge keys to question-answer records.

Each entry contains fields such as:

- question
- answer
- aliases
- evidence_refs

Evidence references point to source identifiers and relevant paper sections.

### Import requirements

Implement:

- JSON schema validation.
- Catalogue version tracking.
- Stable key validation.
- Source-reference validation.
- Duplicate detection.
- Content hashing.
- Idempotent import.
- Clear import errors.
- Read-only access to the original seed catalogue.
- Versioned derived catalogues for experimental edits.

Do not overwrite the supplied source file during normal operation.

Import the catalogue into an isolated demo-specific SQLite repository or equivalent lightweight local repository.

Preserve the key-value semantics.

The original catalogue contains 22 entries and 11 research-paper references. Derive displayed counts from the actual imported file rather than hardcoding those numbers.

The supplied catalogue is a seed derived from paper abstracts and report openings, not an independently verified comprehensive literature review. Preserve this distinction in the UI.

---

## 6. Modifications to Module 1

Extend the existing Streaming Multimodal Perception and Semantic Understanding module.

Preserve:

- Silero VAD.
- LiveKit turn detection.
- Continuous audio acquisition.
- Audio buffers.
- Turn revision management.
- Final audio processing barriers.
- Semantic validation.
- Turn commitment.
- Optional native incremental multimodal prefill.

### 6.1 Task-aware understanding

The audio-language model must now receive a bounded capability-context snapshot.

This snapshot describes:

- Currently enabled capabilities.
- Supported demonstration domain.
- Relevant question topics.
- Supported model and paper names.
- Canonical question keys or shortlisted candidates.
- Domain boundaries.
- Available task operations.
- Expected output schema.

The audio-language model should understand whether the emerging user instruction appears to relate to the supported research domain.

However, domain classification produced by Module 1 is advisory.

Module 2 remains responsible for final capability selection and validation.

Do not permit the audio-language model to create tasks directly.

### 6.2 Capability context versus conversation context

Keep these separate.

Capability context describes what the agent can do.

Conversation context describes what the user and agent have discussed.

Operational context describes active tasks and their outcomes.

Personal memory describes explicitly retained user-specific information.

Do not combine all these categories into an unbounded prompt.

The full Context Manager remains deferred.

Implement a dedicated `CapabilityContextProvider` for registered capability metadata.

Implement a `DemoContextProvider` that exposes bounded metadata from the research catalogue.

Reuse the existing empty and fixture context providers.

Do not implement global personal-memory retrieval.

### 6.3 Progressive understanding

When supported by the audio-language model runtime, emit provisional understanding updates while the user speaks.

Each provisional understanding should include:

- Session ID.
- Turn ID.
- Turn revision.
- Audio boundary.
- Semantic interpretation.
- Speech act.
- Provisional intent.
- Provisional objectives.
- Mentioned entities.
- Domain relevance.
- Possible capability IDs.
- Possible knowledge keys.
- Missing information.
- Corrections.
- Uncertainty.
- Prompt version.
- Capability-context version.
- Model identifier.

Possible domain-relevance values:

- IN_DOMAIN
- POTENTIALLY_IN_DOMAIN
- OUT_OF_DOMAIN
- UNKNOWN

Possible conversational-state values:

- INCOMPLETE
- THINKING_PAUSE
- SELF_CORRECTION
- QUESTION_FORMING
- REQUEST_FORMING
- BACKCHANNEL
- GENERAL_CONVERSATION
- UNKNOWN

These are advisory model outputs, not authoritative turn-completion decisions.

Do not confuse domain relevance with the availability of an answer.

An audio-LLM research question may be in domain but absent from the knowledge catalogue.

### 6.4 Provisional updates must be revision-aware

When the user corrects a previous statement:

- Increment the appropriate understanding revision.
- Invalidate outdated capability candidates.
- Supersede speculative results.
- Prevent stale model outputs from overwriting current state.
- Preserve the final intended meaning.

Do not create durable tasks from provisional understanding.

### 6.5 Native streaming limitations

If the existing audio-language model supports native incremental audio processing, reuse it.

If it only supports complete audio inputs, maintain the existing complete-turn mode.

Optionally support explicitly labelled partial-audio snapshots for experimental understanding.

Partial-audio snapshot inference must not be described as incremental KV-cache processing.

Make this mode configurable and disabled by default if expensive.

Use:

- Minimum new-audio requirements.
- Debouncing.
- Bounded inference frequency.
- Cancellation of superseded requests.
- Maximum concurrent requests.
- Resource contention controls.

Never generate synthetic intermediate understanding states and present them as actual model output.

### 6.6 Model cache isolation

Task-aware prompts and provisional structured decoding must not contaminate the model state subsequently required for final understanding.

Preserve clean context through supported cache isolation, snapshots or separate model sessions.

When such isolation is unsupported, disable unsafe provisional decoding.

Changing a prompt or capability-context version must invalidate incompatible cached prefixes.

---

## 7. Semantic understanding contract

Extend the existing `SemanticUnderstandingState` without introducing demo-specific mandatory fields.

The generic contract should support:

- Speech acts.
- Intent.
- Objectives.
- Entities.
- Parameters.
- References.
- Constraints.
- Dependencies.
- Corrections.
- Ambiguities.
- Domain relevance.
- Candidate capability references.
- Context provenance.
- Understanding status.

Use an optional extension object for domain-specific hints.

For example:

    domain_extensions:
      audio_llm_research_demo:
        mentioned_models:
          - Moshi
        research_topics:
          - full-duplex interaction
        candidate_knowledge_keys:
          - moshi.duplex

The core semantic contract must remain usable when this extension is absent.

The audio-language model must not claim that candidate keys exist unless those keys were supplied in the current capability context.

Module 2 must validate all predicted capability IDs and knowledge keys against the active registry.

---

## 8. Module 2: Capability Selection and Task Orchestration

Implement Module 2 as an independent LangGraph stateful subgraph.

It must consume:

- PROVISIONAL_UNDERSTANDING_UPDATED
- TURN_COMMITTED
- END_CANDIDATE_INVALIDATED
- TURN_ABORTED
- Relevant session and interruption events

Preserve session identity, turn identity, revision and request correlation.

### 8.1 Provisional processing

While the user is still speaking:

- Update draft request state.
- Predict possible capabilities.
- Match potential knowledge keys.
- Maintain candidate rankings.
- Optionally perform cancellable read-only speculative retrieval.
- Publish provisional matching results for inspection.

Do not:

- Create durable tasks.
- Execute externally visible actions.
- Publish a final answer.
- Treat speculative results as committed results.

A provisional match may be persisted in a diagnostic trace, but it must not become an authoritative task record.

### 8.2 Committed processing

When a valid TURN_COMMITTED event arrives:

- Validate its identity and revision.
- Deduplicate the event.
- Finalize the request representation.
- Select a registered capability.
- Validate requested objectives.
- Create or retrieve the appropriate task.
- Execute the registered handler.
- Validate the result.
- Persist the outcome.
- Publish a response state.

Use idempotent processing for repeated committed events.

A new user request asking the same question may create a new task.

Reprocessing the same committed event must not create a duplicate task.

---

## 9. Capability registry

Implement a generic versioned capability registry.

Each capability definition should contain:

- capability_id
- display_name
- description
- capability_version
- plugin_id
- enabled
- supported_domains
- supported_operations
- input_schema
- output_schema
- execution_type
- requires_committed_turn
- requires_approval
- handler_identifier
- timeout_policy
- retry_policy
- documentation_reference

Implement common interfaces equivalent to:

    match(understanding_state, capability_context)

    validate(task_proposal)

    execute(task, execution_context)

    cancel(task_id), where supported

    describe()

Capabilities should explicitly declare whether they are:

- READ_ONLY
- LOCAL_WRITE
- EXTERNAL_WRITE
- LONG_RUNNING
- CONVERSATIONAL

Only read-only research retrieval should be implemented as a real domain handler during this milestone.

The generic framework may reserve interfaces for other execution categories.

Do not implement actual external or enterprise actions.

### Initial demonstration capabilities

Register:

    research.qa.retrieve

    research.paper.retrieve

Support conversational routes:

    conversation.general

    conversation.clarify

    conversation.unsupported

These conversational routes must not create unnecessary durable retrieval tasks.

---

## 10. Question matching

Implement question matching entirely within the research demo plugin.

The matcher receives structured semantic understanding and relevant normalized text.

Do not send raw audio to the matcher.

Use the following matching strategy.

### Stage 1: Exact key validation

If the upstream model predicts a known key, validate that key and verify semantic consistency with the requested objective.

Do not blindly trust upstream key predictions.

### Stage 2: Canonical question matching

Match normalized user queries against canonical catalogue questions.

### Stage 3: Alias matching

Match against supplied aliases and paraphrases.

### Stage 4: Lexical matching

Use a lightweight lexical matching mechanism.

Expose candidate scores and matched terms.

### Stage 5: Optional semantic disambiguation

If lexical matching is insufficient, use the configured Gemma text model to choose among a small shortlist of candidate questions.

The model should receive:

- User semantic objective.
- Candidate question keys.
- Canonical questions.
- Relevant aliases.
- Explicit rejection option.

Require structured output.

The Gemma model must not invent a question key.

Allow an optional local embedding-based matcher through a pluggable interface, but do not introduce a mandatory embedding model or vector database.

### Matching outcomes

Support:

- EXACT_MATCH
- ALIAS_MATCH
- SEMANTIC_MATCH
- AMBIGUOUS_MATCH
- NO_MATCH
- UNSUPPORTED_CAPABILITY

Return:

- Ranked candidates.
- Matching method.
- Raw matching scores where available.
- Accepted key.
- Rejected candidates.
- Threshold configuration.
- Decision reason code.
- Catalogue version.
- Match latency.

Do not present uncalibrated similarity scores as probabilities of correctness.

Use configurable acceptance thresholds and ambiguity margins.

Evaluate thresholds against paraphrased and out-of-domain inputs.

---

## 11. Routing policy

Implement the following generic routes:

### SUPPORTED_TASK

A registered capability can satisfy the requested objective.

Create and execute the appropriate task only after commitment.

### GENERAL_CONVERSATION

The user is engaging in ordinary conversation.

Route directly to the text-response module.

Do not create a retrieval task.

### IN_DOMAIN_NO_MATCH

The request concerns the demo research domain, but the catalogue does not contain a reliable answer.

Return an explicit knowledge-unavailable state.

### NEEDS_CLARIFICATION

Multiple plausible matches exist or necessary references are unresolved.

Generate a clarification directive.

### UNSUPPORTED_ACTION

The user requests an action outside the available capability registry.

Generate a polite limitation response.

Do not pretend that the action was performed.

### MULTIPLE_OBJECTIVES

If a committed turn contains multiple objectives:

- Evaluate each objective independently.
- Preserve expressed dependencies.
- Support multiple read-only retrieval tasks where appropriate.
- Preserve unsupported objectives explicitly.
- Aggregate verified results without hiding partial failures.

Do not implement an autonomous general-purpose workflow planner.

---

## 12. LangGraph orchestration

Implement actual stateful LangGraph nodes equivalent to:

    ingest_understanding_event
    validate_revision
    update_request_state
    update_provisional_candidates
    finalize_committed_request
    select_capability
    build_task_proposal
    validate_task_proposal
    retrieve_existing_task
    persist_task
    dispatch_handler
    apply_handler_result
    validate_result
    persist_task_outcome
    build_conversation_state
    build_clarification_state
    build_unsupported_state
    build_response_state
    publish_response_state
    handle_error

Use conditional edges.

Keep provisional invocations bounded and independently cancellable.

Do not hold the session graph lock throughout expensive model inference or handler execution.

Dispatch long-running operations to workers and return results as typed completion events.

Maintain per-session serialization for authoritative state changes.

Expose the actual compiled LangGraph graph to the frontend.

---

## 13. Task lifecycle

Implement a simple generic task lifecycle.

Supported states:

- PROPOSED
- PENDING
- RUNNING
- COMPLETED
- FAILED
- CANCELLED

Reserve:

- BLOCKED
- PENDING_APPROVAL

These reserved states do not require a full approval workflow in the demo.

### Provisional task proposals

Exist as ephemeral state or diagnostic records.

They are not executable tasks.

Invalidate them when the source understanding revision changes.

### Durable tasks

Create only from committed requests.

Each task should have:

- task_id
- request_id
- session_id
- thread_id
- turn_id
- objective_id
- capability_id
- capability_version
- task_version
- status
- input_payload
- dependency_ids
- idempotency_key
- attempt_count
- created_at
- updated_at
- error_metadata

Use stable idempotency keys derived from committed request identity, objective identity and selected capability identity.

Prevent duplicate tasks after retries and restart.

### Existing task retrieval

Provide generic task-repository operations for:

- Get task by ID.
- Find tasks by request.
- Find tasks by session.
- List tasks by status.
- Retrieve task result.
- Inspect task lifecycle history.

Do not resolve arbitrary user references to authoritative task IDs without sufficient context.

Do not implement general conversational task cancellation for unsupported task categories.

### Result contract

Each task result should contain:

- result_id
- task_id
- status
- result_payload
- evidence_refs
- handler_version
- catalogue_version
- execution_timestamp
- validation_status
- error_metadata

Mark a research retrieval task completed only after the answer has been retrieved and validated.

Task completion does not imply response delivery.

---

## 14. Research demo plugin

Create an isolated package equivalent to:

    plugins/audio_llm_research_demo/

Include:

    manifest.yaml
    catalogue_importer.py
    knowledge_repository.py
    question_matcher.py
    capability_definitions.py
    handlers.py
    context_provider.py
    prompts/
    fixtures/
    tests/

### Research QA handler

Given a validated knowledge key:

- Retrieve the canonical question.
- Retrieve the stored answer.
- Retrieve aliases when requested.
- Resolve the supplied evidence references.
- Return paper metadata.
- Return catalogue version.
- Return source review status.

Do not conduct live web research.

Do not generate new scientific claims.

### Paper retrieval handler

Given a validated source identifier:

- Retrieve paper title.
- Retrieve source URL.
- Retrieve arXiv identifier where available.
- Retrieve publication-year metadata.
- Retrieve associated catalogue questions when requested.

Return structured data.

### Isolation test

Disable or remove the research demo plugin and verify:

- Module 1 still operates.
- Generic capability registry still loads.
- Task orchestration still initializes.
- General conversation still operates.
- No generic source file imports research-specific logic.
- Architecture Explorer identifies the plugin as disabled or absent.

---

## 15. Module 3: Main text model and conversational engagement

Implement a text-only `TextLanguageModelAdapter` for the locally hosted efficient Gemma model.

Use the same adapter for:

- Typed-input semantic understanding.
- Conversational engagement.
- Grounded research responses.
- Clarifications.
- General conversation.
- Unsupported-capability responses.
- Optional candidate disambiguation.

Keep these operations logically separate.

Use independent, versioned prompt profiles for each operation.

Do not repeatedly process the complete audio through Gemma.

Gemma receives structured semantic information and bounded text context.

### 15.1 Input during incomplete turns

Gemma may receive:

- Latest provisional semantic understanding.
- Stable portions of the user's intent.
- Relevant capability candidates.
- Current dialogue context.
- Current voice-controller state.
- Engagement-policy decision.

Do not automatically invoke Gemma for every provisional update.

### 15.2 Engagement policy

Implement a deterministic `EngagementPolicy` before invoking Gemma for provisional conversation.

Inputs:

- Speech activity.
- Silence duration.
- Turn lifecycle.
- Turn revision.
- Provisional semantic state.
- Last engagement timestamp.
- Current response status.
- Existing response epoch.
- Whether assistant output is active.
- Model availability.

Possible decisions:

- WAIT
- CONTINUE_LISTENING
- GENERATE_BACKCHANNEL
- GENERATE_BRIEF_ACKNOWLEDGMENT
- GENERATE_GROUNDED_RESPONSE
- GENERATE_CONVERSATIONAL_RESPONSE
- GENERATE_CLARIFICATION

Default to listening while the user is actively speaking.

Allow configurable brief acknowledgments during appropriate pauses.

Examples:

- "I see."
- "Go on."
- "I’m following."

Do not acknowledge every audio chunk.

Rate-limit provisional engagement.

Make engagement configurable and disable it when it interferes with natural turn-taking.

### 15.3 Provisional engagement restrictions

A provisional engagement response must not:

- Claim a task was completed.
- Announce an unverified research answer.
- Commit a user instruction.
- Create a durable task.
- Infer consent or authorization.
- Interrupt an incomplete thought unnecessarily.
- Reveal internal reasoning.

Attach the current turn revision and response epoch.

Cancel or supersede stale engagement outputs.

Show provisional engagement separately from final responses in the UI.

Because speech playback is not implemented, engagement initially appears as text in the development studio.

Do not claim that text acknowledgments have been spoken or heard.

### 15.4 Grounded response generation

When a verified research result becomes available, provide Gemma with:

- User's committed semantic understanding.
- Retrieved canonical question.
- Retrieved answer.
- Evidence references.
- Relevant response constraints.
- Conversation context.
- Response style.

Generate a natural, concise conversational response.

Scientific claims must remain grounded in the retrieved catalogue answer.

Do not introduce unsupported parameter sizes, benchmark results, training details or architectural claims.

Preserve important qualifications from the catalogue.

If Gemma generates unsupported factual additions, use bounded regeneration or fall back to the stored canonical answer.

Do not describe simple schema validation as comprehensive factual verification.

### 15.5 General conversation

For ordinary conversational inputs:

- Route directly to Gemma.
- Maintain a natural, polite conversational tone.
- Use bounded recent dialogue context.
- Do not require a knowledge-catalogue match.
- Do not create unnecessary tasks.

The research demo should not behave like a rigid FAQ terminal.

However, distinguish ordinary conversation from unsupported research questions and unavailable actions.

If the user asks a technical research question absent from the catalogue, clearly indicate that the curated knowledge base lacks the answer.

Do not silently present Gemma's unsupported prior knowledge as catalogue-grounded information.

### 15.6 Streaming response generation

Where supported, stream generated text incrementally.

Expose:

- Response start.
- Text deltas.
- Response completion.
- Response cancellation.
- Response failure.
- Model latency.
- Prompt version.
- Source result references.

For a stateless complete-response endpoint, display the final text without fabricating token-stream events.

---

## 16. Response coordinator

Implement a generic response coordinator.

It should consume:

- Committed understanding.
- Verified task results.
- Conversational route decisions.
- Clarification states.
- Engagement decisions.

Maintain:

- response_id
- request_id
- session_id
- turn_id
- turn_revision
- response_epoch
- response_type
- response_status
- text_content
- evidence_refs
- source_task_ids
- prompt_version
- model_identifier
- created_at
- completed_at
- delivery_status

Supported response types:

- PROVISIONAL_ENGAGEMENT
- GROUNDED_ANSWER
- GENERAL_CONVERSATION
- CLARIFICATION
- UNSUPPORTED_REQUEST
- KNOWLEDGE_UNAVAILABLE
- ERROR

Use an explicit delivery status.

A response generated by Gemma is not automatically a delivered response.

For this milestone, distinguish:

- Generated.
- Published to UI.
- Acknowledged by UI, where supported.
- Cancelled before publication.
- Partially published.
- Spoken delivery unavailable.

Do not claim spoken delivery.

On barge-in:

- Invalidate the previous response epoch.
- Cancel ongoing text generation where appropriate.
- Prevent stale response deltas from reappearing.
- Continue processing user input.

Do not automatically cancel unrelated durable tasks.

---

## 17. Context management for the demo

The complete Context Manager remains a future module.

However, support sufficient bounded session context to allow this demonstration to carry a natural multi-turn conversation.

### Implement

- Existing `EmptyContextProvider`.
- Existing `FixtureContextProvider`.
- `CapabilityContextProvider`.
- Demo-specific research context provider.
- Minimal bounded session-conversation context provider.

### Minimal session context

The demo session-context provider may include:

- Recent committed user understanding states.
- Recent assistant responses actually published to the UI.
- Current research topic.
- Recently retrieved knowledge keys.
- Relevant task IDs and result summaries.
- Unresolved clarification references.

Use a configurable maximum history length and context-token budget.

Populate this state from typed events.

Do not make it permanent cross-thread personal memory.

Do not record assistant text that was cancelled before being published as if the user received it.

For published text, distinguish UI publication from evidence that the user actually read it.

### Future Context Manager compatibility

Maintain interfaces for future:

- Context Recorder.
- Context Builder.
- Context retrieval.
- Personal memory.
- Thread restoration.
- Operational context.

The minimal demo context provider must be replaceable without modifying the core graph.

Do not automatically promote temporary conversation facts into personal memory.

### Context inspection

For every model invocation, preserve an inspectable context snapshot containing:

- Context provider type.
- Context version.
- Relevant conversation messages.
- Capability metadata.
- Question shortlist.
- Relevant task state.
- Context truncation information.
- Prompt version.

Do not silently insert additional contextual messages.

Make model-side templates visible where the runtime exposes them.

If the serving runtime applies an inaccessible internal chat template, identify that limitation explicitly.

---

## 18. Prompt Registry and Prompt Studio

This is a mandatory requirement.

All application-controlled prompts must be accessible and modifiable from the UI.

Do not hardcode important task-specific prompt text inside inaccessible Python functions.

Maintain a central versioned prompt registry.

### Prompt categories

Create profiles for:

1. Module 1 audio understanding.
2. Module 1 provisional understanding.
3. Module 1 final semantic understanding.
4. Module 1 domain-awareness instructions.
5. Typed-input semantic understanding.
6. Capability selection.
7. Research question matching.
8. Candidate disambiguation.
9. Provisional conversational engagement.
10. General conversation.
11. Grounded research answer generation.
12. Clarification generation.
13. Unsupported request handling.
14. Structured output repair.

Only expose prompts that actually exist in the implementation.

Do not show an unused LLM prompt for deterministic components.

For Silero VAD and LiveKit, expose their inference configuration and thresholds instead of pretending they use language-model prompts.

### Prompt composition

Separate:

- Core system instructions.
- Model-role instructions.
- Demo-specific domain instructions.
- Capability context.
- Conversation context.
- Operational context.
- Current input.
- Structured output schema.
- Response constraints.

The demo plugin should own its domain-specific prompt fragments.

Removing the plugin must remove those fragments from active prompt composition.

### Prompt versioning

Each prompt record should include:

- prompt_id
- prompt_name
- prompt_category
- version
- template
- associated_model_role
- associated_component
- variable_schema
- plugin_id
- content_hash
- status
- created_at
- updated_at
- change_description

Support:

- Draft creation.
- Editing.
- Saving.
- Previewing.
- Testing.
- Activating.
- Comparing versions.
- Rolling back.

Never mutate the historical prompt version associated with an existing trace.

Persist prompt versions in SQLite.

Redis may cache active prompt references, but SQLite remains authoritative.

### Runtime consistency

Pin the active prompt versions for each turn or response operation.

Do not silently change the prompt of an in-flight model request.

Activate incompatible prompt changes at a defined boundary, such as the next turn.

Invalidate incompatible model caches.

Do not allow editable prompt text to bypass deterministic task-commitment rules, schema validation or authorization boundaries.

### Prompt inspection

The UI must display:

- Template text.
- Declared variables.
- Resolved variables.
- Rendered application prompt.
- Associated system and user messages.
- Context snapshot.
- Structured output schema.
- Model parameters.
- Model identifier.
- Prompt version.
- Runtime-added messages or templates where accessible.

Do not expose credentials, secret headers or private model reasoning.

Do not invent the effective server-side prompt if the serving runtime does not expose it.

---

## 19. Initial task-specific prompts

Implement editable seed prompt profiles with behaviour equivalent to the following.

### 19.1 Module 1: Task-aware audio understanding

You are the streaming semantic understanding component of a local voice agent.

You receive user audio and bounded contextual information.

Your responsibility is to understand the user's evolving meaning.

The currently enabled demonstration domain is research questions about audio-language models.

The capability context describes supported question topics and registered capabilities.

Determine whether the user's emerging request is potentially in domain, out of domain or uncertain.

Identify speech acts, objectives, entities, references, constraints, corrections, dependencies and ambiguities.

If the utterance is incomplete, preserve partial understanding without inventing the missing portion.

When the user corrects an earlier statement, preserve the corrected meaning.

You may suggest candidate capability IDs or knowledge keys only from the supplied context.

Your suggestions are provisional until validated by downstream components.

Do not answer research questions directly.

Do not claim that tasks have been created or completed.

Do not invent catalogue entries.

Return the required structured semantic understanding.

### 19.2 Module 2: Candidate disambiguation

You select the most appropriate candidate from a finite supplied catalogue.

You receive the user's semantic objective and a shortlist of canonical research questions.

Choose a candidate only if it directly satisfies the requested objective.

If no candidate is suitable, return NO_MATCH.

If multiple candidates remain plausible, return AMBIGUOUS_MATCH.

Do not invent keys.

Do not answer the research question.

Return the required structured matching output.

### 19.3 Module 3: Provisional engagement

You are the conversational engagement component of a real-time voice agent.

The user may still be speaking or thinking.

Respond only when the engagement policy permits.

Produce a short, natural acknowledgment without claiming that you know the final intent.

Do not answer unfinished questions.

Do not claim that an action has been completed.

Avoid interruptive or repetitive filler.

Keep the acknowledgment brief.

### 19.4 Module 3: Grounded research response

You are the conversational response component of a local research demonstration.

You receive the user's committed request and verified retrieval results.

Explain the supplied answer naturally and accurately.

Preserve source qualifications and evidence references.

Do not invent additional scientific facts.

If the retrieved result does not answer the user's question, state that limitation.

Do not claim that you independently reviewed the full paper.

Respect the user's requested response length and style.

### 19.5 Module 3: General conversation

You are a polite and natural conversational assistant.

The current system supports a limited research demonstration and ordinary conversation.

Respond naturally to general conversational input.

Do not force every utterance into a research task.

If the user requests an unavailable action, explain the limitation without pretending to perform it.

If a research question requires information absent from the curated catalogue, distinguish that from ordinary conversation.

### 19.6 Module 3: Clarification

You receive an unresolved or ambiguous understanding state.

Ask a concise question that resolves the essential missing information.

Do not invent missing parameters or references.

Do not claim that a task has been executed.

All these seed prompts must be editable through Prompt Studio.

---

## 20. Redis integration

Introduce Redis as a local live-coordination and event-transport layer.

Use a configurable local Redis connection.

Reuse an existing local Redis deployment where available.

Provide an optional local Docker Compose configuration for development.

Do not introduce unnecessary distributed infrastructure.

### Redis responsibilities

Use Redis for:

- Live session projections.
- Current provisional understanding.
- Provisional capability candidates.
- Current voice lifecycle projections.
- Active response metadata.
- In-flight inference metadata.
- Response-epoch projections.
- Live task-status projections.
- Active configuration and prompt-version references.
- Inter-module event streams.
- Live debugger telemetry.
- Short-lived cache records.

### SQLite remains authoritative for

- Committed turns.
- Durable task records.
- Task outcomes.
- Prompt versions.
- Knowledge-catalogue metadata.
- LangGraph checkpoints.
- Durable event outbox.
- Durable traces.
- Recorded response metadata.

Do not make Redis and SQLite independently authoritative for the same durable record.

### Runtime memory remains authoritative for

- Raw audio buffers.
- VAD recurrent state.
- Audio encoder state.
- GPU KV-cache tensors.
- Actual inference runtime objects.
- Active real-time playback cancellation state.

Do not serialize large raw tensors or audio streams into Redis merely for visibility.

Expose metadata and bounded diagnostic summaries instead.

---

## 21. Redis key and stream conventions

Use documented, application-owned namespaces.

Suggested key patterns:

    voiceagent:v1:session:{session_id}:live
    voiceagent:v1:session:{session_id}:understanding
    voiceagent:v1:session:{session_id}:candidates
    voiceagent:v1:session:{session_id}:response
    voiceagent:v1:session:{session_id}:context
    voiceagent:v1:task:{task_id}:projection
    voiceagent:v1:prompt:{prompt_id}:active
    voiceagent:v1:inference:{request_id}:status

Suggested streams:

    voiceagent:v1:stream:understanding
    voiceagent:v1:stream:committed_turns
    voiceagent:v1:stream:task_events
    voiceagent:v1:stream:response_events
    voiceagent:v1:stream:diagnostics

Adapt these names to the existing repository while keeping ownership and naming consistent.

Document every key family.

For each key family specify:

- Owner.
- Data type.
- Schema.
- Allowed writers.
- Readers.
- TTL.
- Retention.
- Source of truth.
- Recovery behaviour.

Apply TTLs to appropriate ephemeral records.

Do not silently expire unprocessed durable work without a recovery mechanism.

Do not use Redis keyspace enumeration commands that block the server during normal UI browsing.

Use paginated SCAN-based inspection of approved application namespaces.

---

## 22. Event delivery and consistency

Use Redis Streams for important inter-module events.

Implement:

- Consumer groups where appropriate.
- Explicit acknowledgment.
- Stable event IDs.
- Event deduplication.
- Pending-message inspection.
- Bounded retry.
- Recovery of abandoned pending messages.
- Stream retention policies.

Use Redis Pub/Sub only for disposable live notifications where message loss is acceptable.

### Durable publication

Preserve SQLite transactional outbox semantics.

For committed turns and task results:

- Persist authoritative state and outbox event atomically.
- Publish the outbox event to Redis Streams.
- Record publication progress.
- Retry incomplete publication.
- Deduplicate consumers using stable event IDs.

Do not assume a Redis acknowledgment alone proves that the corresponding SQLite transaction succeeded.

Do not claim exactly-once transport.

Support at-least-once delivery with idempotent consumers.

### Redis failure

If Redis becomes unavailable:

- Preserve committed authoritative records.
- Continue microphone acquisition where feasible.
- Mark coordination infrastructure as degraded.
- Preserve durable events awaiting publication.
- Prevent duplicate task creation.
- Recover projections when Redis returns.

An optional explicitly configured in-process event transport may support standalone tests.

Do not silently switch transports without reporting the active mode.

---

## 23. SQLite persistence

Extend the existing local SQLite storage.

Suggested logical repositories or tables:

    committed_turns
    processed_events
    task_records
    task_results
    task_lifecycle_events
    response_records
    prompt_versions
    active_prompt_references
    catalogue_versions
    execution_traces
    state_snapshots
    event_outbox
    schema_metadata

Keep demo-specific catalogue data in an isolated repository or database.

Maintain application-level uniqueness constraints.

Use transactional state updates and optimistic version checks where appropriate.

Use supported LangGraph SQLite checkpointing.

Do not assume application transactions and LangGraph checkpoint writes automatically share atomicity.

Implement reconciliation after partial persistence failures.

Preserve existing raw-audio retention policies.

---

## 24. State ownership

Explicitly define authoritative ownership.

| State | Owner |
|---|---|
| Raw audio | Audio runtime |
| VAD state | VAD adapter |
| Turn lifecycle | Module 1 voice-session graph |
| Provisional understanding | Module 1 |
| Committed understanding | SQLite committed-turn repository |
| Capability context | Capability registry and provider |
| Provisional capability candidates | Module 2 |
| Capability definitions | Capability registry |
| Task proposals | Module 2 orchestration state |
| Durable task state | Task manager and SQLite task repository |
| Knowledge entries | Isolated demo knowledge repository |
| Task results | Registered handler and validated result repository |
| Response generation state | Response coordinator |
| Live state projections | Redis projection publishers |
| Prompt versions | Prompt registry and SQLite |
| Demo conversation context | Bounded session-context provider |
| GPU KV cache | Model runtime |
| Future personal memory | Future memory workflow |

The UI is not authoritative for agent state.

Redis live projections are not authoritative for durable task outcomes.

The language models do not directly mutate operational state.

Every authoritative mutation must occur through an appropriate validated system component.

---

## 25. Development Studio requirements

Extend the existing frontend.

Maintain a consistent black-and-grey theme.

Use the existing frontend stack where possible.

Recommended technologies for a new implementation:

- React.
- TypeScript.
- React Flow.
- FastAPI.
- WebSockets.
- REST.
- JSON viewers.
- Monospace inspectors.
- Suitable plotting components.

Use local assets.

Do not rely on cloud-hosted UI dependencies during normal offline operation.

### Primary navigation

Provide:

1. Overview.
2. Agent Playground.
3. Architecture Explorer.
4. Execution Debugger.
5. State Explorer.
6. Task Manager.
7. Capability Registry.
8. Research Knowledge Catalogue.
9. Prompt Studio.
10. Redis Explorer.
11. SQLite Inspector.
12. Model Playground.
13. Sessions and Replay.
14. Evaluation.
15. Documentation.
16. Settings.

Every page must be connected to actual backend data.

Do not display fabricated state changes, model outputs or successful executions.

---

## 26. Agent Playground

Provide an agent-style conversational interface.

Support:

- Typed input.
- Microphone recording.
- Continuous voice-session mode.
- Audio file upload.
- Session selection.
- Context-provider selection.
- Active demo-plugin selection.

### Call interface

Preserve:

- Start call.
- End call.
- Mute.
- Unmute.
- Call duration.
- Live microphone level.
- Speech activity.
- Turn completion.
- Connection status.

Allow continuous listening across multiple turns.

Display generated text responses from Gemma.

Actual spoken responses remain unavailable until the speech-generation module is implemented.

Clearly label the current call mode as continuous audio input with text response.

Do not present the call as an operational full-duplex speech-to-speech system.

### Conversation display

Show:

- User input.
- Optional transcript.
- Provisional semantic interpretation.
- Current domain relevance.
- Candidate capability.
- Selected task.
- Retrieved answer.
- Gemma-generated response.
- Evidence references.
- Task status.
- Response status.
- Latency.

Allow expanding each conversational turn into its full execution details.

Provide an Open Debugger action for every request.

Allow showing or hiding provisional engagement messages.

---

## 27. Architecture Explorer

Maintain three distinct graph representations.

### Level 1: System architecture

Display the complete high-level architecture including:

- Module 1.
- Module 2.
- Module 3.
- Capability Registry.
- Prompt Registry.
- Context providers.
- Redis.
- SQLite.
- Research demo plugin.
- Future Context Manager.
- Future task capabilities.
- Future Talker and TTS.

Show data, control, context, persistence and event relationships.

Clicking a module must navigate to its detailed graph.

### Level 2: Module architecture

Expose the actual internal components of Modules 1, 2 and 3.

For Module 1, include:

- Audio acquisition.
- Preprocessing.
- VAD.
- Audio buffering.
- Turn detection.
- Voice controller.
- Audio-language model.
- Capability context.
- Prompt composition.
- Provisional understanding.
- Finalization.
- Commitment.

For Module 2, include:

- Understanding-event consumer.
- Candidate matcher.
- Capability selector.
- Capability registry.
- Task proposal.
- Task validation.
- Task repository.
- Registered handler.
- Research knowledge repository.
- Result validation.
- Response-state publication.

For Module 3, include:

- Engagement policy.
- Response directives.
- Text-model prompt composition.
- Gemma text inference.
- Response validation.
- Response coordinator.
- Streaming text output.
- Cancellation handling.

### Level 3: Actual executable LangGraph graphs

Export the actual compiled graphs or their verified structural representations.

Do not maintain a fake duplicate executable graph in frontend code.

Show:

- Actual nodes.
- Actual conditional edges.
- Retry paths.
- Error paths.
- Invalidation paths.
- Worker boundaries.

Distinguish conceptual components from executable LangGraph nodes.

### Graph inspection

Clicking a component or node should open:

- Responsibilities.
- Implementation status.
- Input and output schemas.
- State ownership.
- Code references.
- Documentation references.
- Associated prompt.
- Associated model.
- Selected request's actual inputs and outputs.
- Execution history.
- State mutations.
- Timing.

Allow navigation directly from a graph node to its prompt, model, Redis state or SQLite records.

---

## 28. Live Execution Debugger

The debugger must expose the actual end-to-end execution of an input.

Provide an execution graph, event timeline and inspector.

Show the combined progression:

    Audio received
    Speech detected
    Provisional understanding updated
    Domain relevance updated
    Candidate capability selected
    Candidate question matched
    Endpoint accepted
    Final understanding generated
    Turn committed
    Task created
    Task persisted
    Handler executed
    Answer retrieved
    Result validated
    Gemma response generated
    Response published

Actual traces may skip stages depending on the route.

For every executed node display:

- Input payload.
- Output payload.
- Model request metadata.
- Permitted raw model output.
- Parsed structured output.
- Prompt version.
- Rendered application prompt.
- Context snapshot.
- Previous state.
- Updated state.
- State diff.
- Selected outgoing edge.
- Decision reason code.
- Start timestamp.
- End timestamp.
- Duration.
- Error information.
- Retry information.
- Related Redis event.
- Related SQLite record.

Show when a state was proposed, applied, invalidated or persisted.

Do not conflate provisional understanding with committed understanding.

Show concurrent inference spans as concurrent rather than inventing a sequential ordering.

### Replay

Support:

- Recorded trace playback.
- Deterministic mock execution replay.
- Re-execution of retained input.
- Comparison of executions using different prompt versions.
- Comparison using different matching thresholds.

Do not rerun side effects during recorded trace playback.

---

## 29. Redis Explorer

Create a dedicated Redis inspection page.

This is mandatory.

Provide:

### Server information

- Connection status.
- Configured server identifier.
- Redis version.
- Memory usage.
- Database information.
- Relevant application-key count.
- Stream count.
- Connection errors.

### Key browser

Display only approved application namespaces.

Support:

- Search.
- Prefix filtering.
- Pagination.
- Data-type filtering.
- TTL inspection.
- Value inspection.
- JSON formatting.
- Last application-recorded update timestamp, where available.
- Associated session.
- Associated task.
- Associated component.
- Source-of-truth reference.

Distinguish keys whose last update time is unknown.

Do not fabricate creation or modification timestamps that Redis does not provide.

### Live session state

Display:

- Current provisional understanding.
- Domain relevance.
- Current candidate capabilities.
- Candidate knowledge keys.
- Current turn revision.
- Response epoch.
- In-flight model requests.
- Current response metadata.
- Task projections.

### Stream inspector

Display:

- Stream name.
- Message count.
- Recent messages.
- Stream entry IDs.
- Consumer groups.
- Consumer names.
- Pending-message counts.
- Acknowledgment status where observable.
- Delivery attempts where available.
- Message payloads.
- Correlation IDs.
- Related traces.

Allow selecting an event and opening the associated execution trace.

### Controls

Use read-only inspection by default.

Provide explicit refresh.

Allow safe, scoped reset of disposable demo state only through validated backend operations, with confirmation.

Do not expose an arbitrary Redis command console.

Do not expose FLUSHALL or unrestricted deletion controls.

Do not allow editing Redis projections to bypass the actual agent state machine.

---

## 30. SQLite Inspector

Provide a dedicated read-only database inspection interface.

Expose:

- Database identity.
- Application schema.
- Approved table names.
- Row counts.
- Pagination.
- Record filters.
- Primary keys.
- Relevant uniqueness constraints.
- Record versions.

Provide detailed inspection for:

- Committed understanding records.
- Task records.
- Task outcomes.
- Task lifecycle events.
- Prompt versions.
- Knowledge-catalogue versions.
- Response records.
- Outbox events.
- Trace snapshots.
- LangGraph checkpoint metadata.

Connect records to their originating request and execution trace.

Where a Redis projection exists, display a comparison between:

- Live Redis state.
- Authoritative SQLite state.

Clearly indicate temporary projection lag or inconsistency.

Do not expose unrestricted SQL execution.

---

## 31. Research Knowledge Catalogue UI

Create a dedicated page showing the complete imported JSON knowledge catalogue.

Display:

- Catalogue ID.
- Catalogue version.
- Schema version.
- Scope.
- Review status.
- Source file information.
- Content hash.
- Number of questions.
- Number of paper references.

Provide a searchable question table.

Columns:

- Knowledge key.
- Canonical question.
- Answer preview.
- Research topic.
- Source paper.
- Alias count.
- Catalogue version.

Clicking a question must open:

- Full canonical question.
- Full stored answer.
- All aliases.
- Source identifiers.
- Paper titles.
- Source URLs.
- Evidence sections.
- Catalogue provenance.

### Research paper browser

Provide a separate view of all supplied sources.

Display the associated questions for each paper.

Allow opening source URLs explicitly.

Do not perform background web research.

### Catalogue experimentation

Allow:

- Importing a validated replacement catalogue.
- Creating a derived experimental version.
- Editing questions.
- Editing aliases.
- Editing answers.
- Enabling or disabling entries.
- Reviewing differences.
- Activating a catalogue version.
- Rolling back.

Preserve the original imported catalogue.

Label user-edited answers as experimental or modified.

Do not automatically label edited answers as source-verified.

### Matching playground

Allow entering a text question or selecting an existing semantic understanding.

Display:

- Normalized query.
- Candidate keys.
- Exact-match results.
- Alias-match results.
- Lexical scores.
- Optional semantic disambiguation output.
- Final accepted key.
- Rejection reason.
- Matching latency.

Allow testing candidate matching without creating a durable task.

---

## 32. Task Manager UI

Create a task inspection and management page.

Display:

- Proposed candidates.
- Pending tasks.
- Running tasks.
- Completed tasks.
- Failed tasks.
- Cancelled tasks.

Clearly separate ephemeral proposals from persisted tasks.

Provide:

- Task ID.
- Request ID.
- Source turn.
- Objective ID.
- Capability.
- Task version.
- Status.
- Created time.
- Updated time.
- Handler.
- Result status.

Clicking a task should expose:

- Original understanding state.
- Task proposal.
- Validated parameters.
- Selected capability.
- Lifecycle history.
- Execution attempts.
- Result payload.
- Evidence references.
- Idempotency key.
- Related Redis projections.
- Related SQLite records.
- Related response.
- Execution trace.

Expose task cancellation only where supported.

Do not allow arbitrary status editing.

Do not make a task completed merely because a user changes a UI field.

---

## 33. Capability Registry UI

Display all registered capabilities.

For each capability show:

- Capability ID.
- Plugin.
- Version.
- Description.
- Enabled status.
- Supported domain.
- Input schema.
- Output schema.
- Execution type.
- Handler.
- Approval requirements.
- Commit requirements.
- Associated prompts.
- Associated documentation.

Allow enabling or disabling supported demo capabilities through validated configuration.

Apply capability changes at defined lifecycle boundaries.

Do not invalidate an in-flight task silently.

Expose the exact capability-context snapshot provided to Module 1.

Allow inspecting how enabling or disabling a capability changes the upstream model's task-awareness context.

---

## 34. Prompt Studio UI

Implement a complete prompt-management interface.

Use a three-panel layout.

### Left panel

Prompt registry tree grouped by:

- Module 1.
- Module 2.
- Module 3.
- Core prompts.
- Demo-specific prompts.
- Structured output repair.
- Experimental prompts.

### Center panel

Prompt editor displaying:

- Editable template.
- Template variables.
- Associated model.
- Current version.
- Active status.
- Associated component.

### Right panel

Prompt preview and execution results:

- Resolved variables.
- Rendered application prompt.
- Context.
- Output schema.
- Model output.
- Parsed output.
- Validation results.
- Latency.
- Version comparison.

Provide actions:

- Save draft.
- Test draft.
- Activate version.
- Compare versions.
- Roll back.
- Restore seed template.
- Export prompt.
- Open related model playground.
- Open related architecture node.

Test prompt drafts using isolated sessions.

Do not contaminate live model caches.

Do not modify active agent state through a draft prompt test.

Show the prompt version used in every actual model invocation.

Ensure there are no undisclosed application-controlled prompt transformations.

---

## 35. Model Playground

Extend the existing model playground.

Provide independent sections for:

- Silero VAD.
- LiveKit turn detector.
- Audio-language understanding model.
- Gemma text model.

For Silero expose:

- Input audio.
- Frame probabilities.
- Speech onset.
- Speech offset.
- Configured thresholds.
- Inference latency.

For LiveKit expose:

- Audio windows.
- Completion probabilities.
- Turn decisions.
- Configured threshold.
- Input metadata.
- Inference latency.

For the audio-language model expose:

- Input audio.
- Task-awareness prompt.
- Capability context.
- Provisional understanding.
- Final understanding.
- Raw permitted output.
- Parsed semantic state.
- Runtime capability report.

For Gemma expose:

- Text input.
- Prompt profile.
- Context.
- Candidate shortlist where relevant.
- Structured output or generated conversational text.
- Streaming behavior.
- Inference parameters.
- Model latency.

Model playground requests must not create agent tasks unless explicitly submitted through the actual graph.

---

## 36. State Explorer

Extend the existing State Explorer to cover all three modules.

Provide sections for:

- Voice-session state.
- Audio metadata.
- Semantic understanding.
- Capability candidates.
- Committed request.
- LangGraph state.
- Task state.
- Task results.
- Response state.
- Context snapshots.
- Prompt versions.
- Redis projections.
- SQLite authoritative records.
- Neural runtime metadata.

Every state category must show:

- Authoritative owner.
- Current value.
- Previous value where available.
- Version.
- Mutation history.
- Mutation reason.
- Source event.
- Persistence location.
- Lifecycle.

Do not expose raw GPU KV-cache tensors.

Display supported cache metadata and validity instead.

---

## 37. Overview dashboard

Show actual system health.

Include:

- Silero status.
- LiveKit status.
- Audio-language model status.
- Gemma text-model status.
- Redis connectivity.
- SQLite availability.
- LangGraph checkpointer status.
- Active demo plugin.
- Active catalogue version.
- Active prompt versions.
- Active sessions.
- Current provisional requests.
- Pending tasks.
- Completed tasks.
- Failed tasks.
- Response generation status.
- Recent errors.

Show real counts derived from backend state.

Do not hardcode demonstration metrics.

---

## 38. API and WebSocket integration

Extend FastAPI with typed endpoints supporting the UI.

Suggested API groups:

    /api/v1/architecture
    /api/v1/graphs
    /api/v1/sessions
    /api/v1/understanding
    /api/v1/capabilities
    /api/v1/tasks
    /api/v1/results
    /api/v1/responses
    /api/v1/catalogues
    /api/v1/knowledge
    /api/v1/matching
    /api/v1/prompts
    /api/v1/redis
    /api/v1/storage
    /api/v1/models
    /api/v1/traces
    /api/v1/evaluations
    /api/v1/documentation
    /api/v1/settings

Use WebSockets for:

- Audio input.
- Live session telemetry.
- Provisional semantic updates.
- Capability candidate updates.
- Task lifecycle events.
- Model inference events.
- Text response streaming.
- Debugger state mutations.

Use bounded telemetry buffers.

Throttle high-frequency audio measurements.

Preserve critical task and commitment events.

Support reconnection using authoritative state snapshots and event cursors.

Do not allow the browser to directly access Redis credentials or database connections.

All access must pass through validated backend interfaces.

---

## 39. Observability

Extend existing observability infrastructure across all modules.

Use shared correlation identifiers.

Every inference, matching operation, graph node, persistence operation and response-generation operation should emit meaningful spans.

Include:

- trace_id
- span_id
- parent_span_id
- session_id
- turn_id
- turn_revision
- request_id
- task_id
- response_id
- component_id
- graph_node_id
- model_identifier
- prompt_version
- context_version
- catalogue_version
- event_id
- input_reference
- output_reference
- state_version_before
- state_version_after
- state_diff
- execution_status
- timing
- error_metadata

Where applicable, include:

- Redis stream ID.
- SQLite record ID.
- Candidate matching method.
- Candidate scores.
- Result validation outcome.
- Response-epoch validity.

Record actual observable outputs.

Do not expose private model reasoning or fabricate hidden representations.

Protect sensitive information through configurable trace retention and redaction.

---

## 40. Documentation

Extend the repository documentation and render it inside the Documentation Center.

Create or update:

- System architecture.
- Module 1 architecture.
- Module 2 architecture.
- Module 3 architecture.
- High-level graph.
- Detailed component graphs.
- Actual LangGraph execution graphs.
- State ownership matrix.
- Model interfaces.
- Capability registry.
- Task lifecycle.
- Semantic understanding contract.
- Response-state contract.
- Prompt composition.
- Prompt versioning.
- Demo plugin design.
- Knowledge catalogue schema.
- Question matching.
- Context providers.
- Engagement policy.
- Redis key catalogue.
- Redis stream contracts.
- SQLite schema.
- Source-of-truth boundaries.
- Event delivery guarantees.
- Concurrency.
- Restart recovery.
- Observability.
- UI architecture.
- API reference.
- Evaluation methodology.
- Development guide.

For every state category document:

- Owner.
- Allowed readers.
- Allowed writers.
- Persistence mechanism.
- Mutation mechanism.
- Versioning.
- Lifecycle.
- Invalidation.
- Recovery.

For every Redis key family document:

- Data type.
- Schema.
- Owner.
- TTL.
- Source of truth.
- Consumers.
- Recovery behaviour.

Maintain architecture decision records for major decisions.

Cite official technical documentation where appropriate:

- Redis Streams.
- Redis Pub/Sub.
- LangGraph persistence.
- Gemma model documentation.
- Silero VAD.
- LiveKit turn detection.

Include source-code references for verified implementation details.

Distinguish proposed architecture from implemented behaviour.

Make documentation searchable and accessible directly from graph nodes.

---

## 41. Evaluation framework

Extend the existing ATF framework.

Evaluate separate dimensions.

### Module 1 understanding

- Speech-act accuracy.
- Intent accuracy.
- Objective extraction.
- Entity extraction.
- Domain relevance.
- Self-correction handling.
- Provisional understanding stability.
- Endpoint correctness.

### Module 2 matching and traversal

- Correct capability selection.
- Correct knowledge-key selection.
- Exact-match accuracy.
- Paraphrase-match accuracy.
- Out-of-domain rejection.
- In-domain no-match detection.
- Ambiguity detection.
- Invalid candidate rejection.
- Task deduplication.
- Valid graph traversal.
- Correct state mutations.

### Module 3 response quality

- Grounded factual consistency.
- Preservation of source qualifications.
- Appropriate conversational response.
- Appropriate clarification.
- Unsupported-action honesty.
- Engagement appropriateness.
- Repetitive acknowledgment rate.
- Stale-response suppression.

### Infrastructure

- Redis event-delivery recovery.
- Pending-message recovery.
- SQLite persistence.
- Outbox reconciliation.
- Session isolation.
- Prompt-version consistency.
- Cache invalidation.
- Plugin isolation.
- Restart recovery.

### Performance

Measure:

- Audio processing latency.
- Endpoint decision latency.
- Provisional understanding latency.
- Final understanding latency.
- Capability matching latency.
- Task persistence latency.
- Handler execution latency.
- Gemma time to first text token where supported.
- Complete response latency.
- End-of-speech to first substantive text.
- End-of-speech to final response.
- Debug instrumentation overhead.

Report p50 and p95 with sample counts.

Do not claim speech-output latency because TTS and playback are not implemented.

Keep mock tests separate from actual model evaluations.

---

## 42. Required test scenarios

Implement automated tests covering at least the following.

### Supported research question

User: How does Moshi achieve full duplex?

Expected:

- In-domain understanding.
- Correct matching to moshi.duplex.
- One durable retrieval task.
- Verified catalogue answer.
- Grounded Gemma response.
- Correct paper reference.

### Paraphrased research question

User: How can Moshi listen and speak at the same time?

Expected:

- Match the same appropriate knowledge entry.

### Self-correction

User: Explain Qwen's architecture... actually, how does Moshi handle overlapping speech?

Expected:

- Superseded Qwen candidate.
- Final Moshi candidate.
- No durable task for the abandoned question.
- One appropriate committed retrieval task.

### Long incomplete pause

User: What is the difference between...

Expected:

- Provisional understanding.
- No durable task.
- Continue listening.
- No substantive premature answer.

### General conversation

User: How are you doing?

Expected:

- General conversational route.
- Natural Gemma response.
- No research retrieval task.

### In-domain missing answer

User asks a research question not present in the supplied catalogue.

Expected:

- Domain relevance preserved.
- No unreliable forced match.
- Knowledge-unavailable response.

### Unsupported action

User: Book me a flight to Delhi.

Expected:

- Unsupported-action route.
- Polite limitation.
- No fabricated execution.

### Multiple research objectives

User requests two supported research facts.

Expected:

- Two independently matched objectives.
- Appropriate retrieval tasks.
- Combined grounded response.

### Ambiguous reference

User: Explain that architecture.

Expected:

- Resolve from bounded context when sufficient.
- Otherwise request clarification.

### Conversational follow-up

User asks about Moshi, receives an answer and then asks: What latency did it achieve?

Expected:

- Use current bounded conversation context.
- Match the appropriate latency entry where available.
- Preserve the original paper's qualification.

### Prompt modification

Edit the domain-awareness prompt.

Expected:

- New prompt version.
- Updated behaviour tested in isolation.
- Existing traces retain previous prompt version.
- Active in-flight inference remains unchanged.

### Prompt rollback

Activate an earlier prompt version.

Expected:

- Correct active-version change.
- Incompatible cache invalidation where necessary.

### Catalogue replacement

Activate a derived catalogue version.

Expected:

- Matching uses the correct catalogue.
- Historical results preserve their original catalogue version.

### Plugin disablement

Disable the research demo.

Expected:

- General conversation continues.
- Research task capabilities are unavailable.
- Core agent code remains functional.

### Provisional engagement

Simulate a suitable pause.

Expected:

- Optional brief acknowledgment according to policy.
- No task creation.
- No unverified completion claim.

### Engagement cancellation

Resume speaking while an acknowledgment is being generated.

Expected:

- Stale acknowledgment cancelled or suppressed.

### Duplicate committed event

Deliver the same committed event twice.

Expected:

- One durable task per objective and capability identity.

### Redis restart

Interrupt Redis availability and restore it.

Expected:

- Durable SQLite state preserved.
- Outbox publication recovered.
- Live projections reconstructed.
- No duplicate tasks.

### Worker restart

Interrupt a Redis consumer after task execution but before acknowledgment.

Expected:

- Idempotent reprocessing.
- No duplicate committed task or outcome.

### Trace inspection

Select a completed request in the UI.

Expected:

- All meaningful actual node executions visible.
- Actual model outputs inspectable.
- Prompt versions accessible.
- Redis events linked.
- SQLite records linked.
- State mutations visible.

### Model playground isolation

Run independent model tests.

Expected:

- No unintended agent-task creation.
- No live-session context contamination.

### Session isolation

Run two sessions simultaneously.

Expected:

- No shared provisional states.
- No cross-session task leakage.
- No cross-session model-cache leakage.

---

## 43. Repository structure

Adapt the existing repository rather than unnecessarily reorganizing it.

Suggested additional structure:

    src/voice_agent/
        orchestration/
            graph.py
            state.py
            schemas.py
            selector.py
            registry.py
            task_manager.py
            task_repository.py
            dispatcher.py
            events.py

        response/
            schemas.py
            engagement_policy.py
            text_model.py
            coordinator.py
            validator.py

        prompts/
            registry.py
            schemas.py
            repository.py
            composer.py
            versioning.py

        context/
            capability_provider.py
            session_provider.py
            schemas.py

        plugins/
            audio_llm_research_demo/
                manifest.yaml
                catalogue_importer.py
                knowledge_repository.py
                question_matcher.py
                handlers.py
                context_provider.py
                prompts/
                tests/

        storage/
            redis_client.py
            redis_projections.py
            redis_streams.py
            sqlite_repository.py
            outbox.py

        observability/
            tracer.py
            state_diff.py
            correlation.py

        architecture/
            registry.py
            graph_export.py

    data/
        catalogues/
            audio_llm_demo_qa_catalogue.json

    frontend/
        src/
            pages/
                Playground
                Architecture
                Debugger
                StateExplorer
                Tasks
                Capabilities
                KnowledgeCatalogue
                PromptStudio
                RedisExplorer
                SQLiteInspector
                ModelPlayground
                Sessions
                Evaluation
                Documentation
                Settings

    docs/
        architecture/
        contracts/
        storage/
        prompts/
        adr/

Maintain one shared backend orchestration implementation for the CLI and UI.

---

## 44. Security and offline operation

Default to local-only operation.

Allow explicitly configured private-network model endpoints.

Do not automatically use cloud services.

Do not expose Redis or SQLite directly to the browser.

Do not expose:

- Arbitrary SQL execution.
- Arbitrary Redis commands.
- Shell execution.
- Credentials.
- Unrestricted filesystem access.
- Private model reasoning.

Validate all user-edited configuration and catalogue records.

Do not allow prompt editing to grant new tool permissions.

Treat knowledge-catalogue content as data.

Do not execute instructions embedded in catalogue answers or retrieved documents.

Protect session isolation.

Preserve configurable retention for semantic content and debug traces.

Keep raw audio retention disabled by default.

Document any data retained in Redis persistence files, SQLite or trace storage.

---

## 45. Implementation order

Implement in the following sequence:

1. Inspect the existing repository and Module 1 implementation.
2. Verify actual model interfaces.
3. Inspect the supplied JSON catalogue.
4. Define generic capability and task contracts.
5. Implement the isolated research demo plugin.
6. Implement catalogue import and validation.
7. Implement candidate matching.
8. Implement Module 2 LangGraph state and transitions.
9. Implement durable task persistence.
10. Implement Redis connection and event streams.
11. Implement transactional outbox integration.
12. Implement live Redis state projections.
13. Implement the versioned prompt registry.
14. Add capability-context injection to Module 1.
15. Add provisional domain-awareness and candidate hints.
16. Implement the Gemma text-model adapter.
17. Implement the engagement policy.
18. Implement grounded and general conversational response generation.
19. Implement bounded demo session context.
20. Implement response cancellation and epoch handling.
21. Extend observability.
22. Extend architecture metadata and actual graph exports.
23. Extend FastAPI and WebSocket interfaces.
24. Extend Agent Playground.
25. Implement Research Knowledge Catalogue.
26. Implement Capability Registry UI.
27. Implement Task Manager UI.
28. Implement Prompt Studio.
29. Implement Redis Explorer.
30. Implement SQLite Inspector.
31. Extend the Execution Debugger.
32. Extend Model Playground.
33. Update documentation.
34. Execute automated tests.
35. Execute available real-model smoke tests.
36. Execute research matching evaluations.
37. Report actual results and blockers.

Do not replace the existing audio-understanding implementation merely to simplify integration.

---

## 46. Definition of done

The milestone is complete when:

- Module 1 exposes task-aware semantic understanding.
- Provisional states are revision-aware.
- Domain relevance is observable.
- The supplied research catalogue is imported successfully.
- All questions, answers, aliases and source references are accessible in the UI.
- The research demo is isolated and replaceable.
- Module 2 selects registered capabilities.
- Committed requests produce durable tasks where appropriate.
- Duplicate task creation is prevented.
- Verified research answers are retrieved.
- Gemma text generation produces grounded responses.
- General conversation operates without research task creation.
- Unsupported requests are handled honestly.
- Optional provisional engagement operates through an explicit policy.
- Redis live state and streams are inspectable.
- SQLite authoritative records are inspectable.
- All application-controlled prompts are visible.
- Prompts can be edited, tested, activated and rolled back.
- Actual model context is inspectable where supported.
- Prompt and catalogue versions are associated with execution traces.
- High-level and detailed architecture graphs are navigable.
- Actual LangGraph execution graphs are visible.
- Clicking a node exposes actual inputs, outputs and state changes.
- Model inference results are inspectable.
- The call interface supports continuous audio input and text responses.
- Unsupported speech-output functionality is clearly identified.
- State ownership is explicitly documented.
- Existing Module 1 functionality is preserved.
- Automated tests have been executed.
- Real-model integration has been tested wherever the local endpoints are available.

The architecture must remain suitable for replacing the entire research demo with the real enterprise capability catalogue later.

---

## 47. Final implementation report

After implementation, provide:

- Files created.
- Files modified.
- Existing functionality preserved.
- Architecture changes.
- Actual model identities.
- Verified model capabilities.
- LangGraph node and edge definitions.
- Redis key and stream catalogue.
- SQLite schema.
- Capability registry.
- Imported catalogue validation results.
- Prompt profiles and versions.
- State ownership matrix.
- Context-management behaviour.
- Task lifecycle guarantees.
- Response-generation behaviour.
- UI screenshots from the implemented application.
- Actual tests executed.
- Passed and failed tests.
- Actual latency results.
- Known limitations.
- Remaining blockers.
- Decisions made without explicit user guidance.
- Exact startup instructions.

Do not claim successful execution of tests that were not run.

Do not report invented model-performance results.

If a local model endpoint is unavailable, complete the deterministic infrastructure and identify the integration blocker.

The governing architectural principle is:

Continuous audio understanding → Evolving semantic state → Capability selection → Stateful task execution → Verified result → Natural conversational response.

Keep the actual domain plugin replaceable.

Keep all meaningful intermediate states observable.

Keep prompts configurable.

Keep state ownership explicit.

Keep future enterprise functionality separate from the temporary research demonstration.