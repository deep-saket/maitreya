# Replaceable capabilities, durable tasks and response delivery

Status: implemented; live Foundation and Redis qualification blocked on local services as of 17 December 2026.

The new milestone needs read-only research retrieval, conversational text and editable prompts without coupling generic agent infrastructure to the supplied domain catalogue. SQLite already owns semantic commitment/outbox; raw audio cannot become durable transport state.

Decision: inject a versioned DomainPlugin protocol into a real Module 2 LangGraph. Keep the exact supplied seed and derived catalogue versions in an isolated SQLite repository. Use transactional task/result/outbox state and durable event/task/result uniqueness. Redis streams provide at-least-once coordination and disposable TTL projections. Explicit in-process transport reuses the same consumer for standalone operation; outages never silently change transport.

Prompt profiles are immutable SQL versions with an active pointer. Calls snapshot their profile/context before inference. Text responses use the Foundation text-only adapter and conservative canonical-answer grounding fallback. Response epochs are captured when accepted input begins and preserved through delayed outbox delivery. Provisional candidate updates have an invalidation generation independent of durable task state. UI publication/acknowledgment are distinct from future spoken output.

Alternatives rejected: embedding demo matching in generic orchestration; Redis as task authority; fabricated token streaming; trusting model-produced task/result identities; mutating active prompt text; retrying arbitrary external effects after a crash. The current plugin exposes READ_ONLY capabilities only.

Consequences: replacement enterprise plugins can use the same contracts, but consequential actions require explicit permission/idempotency design. Worker-side cancellation and native cache/session reuse remain unknown/unsupported. Extractive grounding can reject otherwise valid paraphrases; that conservative behavior is visible in generation metadata. SQL/schema migrations, retention and multi-worker qualification remain open.

Evidence: [deterministic integration tests](../../voice_agent/tests/test_agent_milestone.py), [browser scenarios](../../voice_agent/frontend/e2e/studio.spec.ts), [current diagnostics](../streaming-runtime-diagnostics.json). See [architecture](../streaming-tasks-architecture.md) and [delivery](../redis-coordination.md) for ownership and actual protocols. No new live inference success is claimed.
