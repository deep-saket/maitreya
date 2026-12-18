# Context management

The Module 1 context node snapshots the selected EmptyContextProvider or controlled FixtureContextProvider, then adds separately named capability, conversation and operational context. Each turn records configuration/context versions and pinned prompt references. Model context is visible as redacted structured data in trace inputs and checkpoints.

The bounded session provider derives recent user objectives, published assistant text, delivery status, relevant task IDs and recent knowledge keys from the same session. Defaults are six dialogue pairs and a 10,000-character budget; settings bound both. Truncation metadata is exposed. Unpublished/cancelled generations are excluded. UI publication and browser acknowledgment remain distinct; neither means the user heard or accepted an answer.

Capability context comes from the injected registry and preserves enabled capability/version/schema metadata. Operational task summaries are separate from conversational history. Research catalogue data is supplied only by the plugin; it is not personal memory. Model prompts treat all retrieved/user/context content as data.

Prompt Studio previews and model tests are isolated. They cannot change live session context or create tasks. Activating a prompt affects new calls; requests already in flight retain their version snapshot. Catalogue activation similarly affects new proposals, while existing tasks pin their catalogue version.

The full Context Manager, persistent personal memory, cross-thread retrieval, tensor caches and reusable inference-session handles remain unavailable. Historical traces are inspectable records, not automatically retrieved memory. No session reads another session's dialogue or task context.

Sources: [core context node](../voice_agent/src/voice_agent/core.py), [bounded provider](../voice_agent/src/voice_agent/response/context.py), [response composition](../voice_agent/src/voice_agent/response/coordinator.py), [prompt registry](../voice_agent/src/voice_agent/prompts/registry.py).
