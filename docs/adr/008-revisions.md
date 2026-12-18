# Revision-based finalization

## Status

Implemented, experimental.

## Context

Speech may resume while acoustic turn checking or understanding is in flight.

## Alternatives considered

Commit every result unconditionally or block acquisition during inference.

## Decision

Invalidate pending work on detected resumption and check a request-local guard before commit.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Remote worker cancellation is not guaranteed; real audio watermark races need qualification.
