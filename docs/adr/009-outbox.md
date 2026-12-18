# Transactional outbox

## Status

Implemented producer and at-least-once consumer; extended by [ADR 012](012-tasks-prompts-and-delivery.md).

## Context

Commitment and event production must not diverge after a crash.

## Alternatives considered

Separate insert operations or ephemeral-only publication.

## Decision

Insert turn and outbox atomically under uniqueness constraints.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

SQLite outbox entries feed Redis streams or an explicitly selected in-process consumer. Processed-event, task and result identities protect recovery from duplicate delivery. Outages remain visible and pending.
