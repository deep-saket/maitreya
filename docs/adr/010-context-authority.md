# Context ownership

## Status

Implemented.

## Context

UI caches and fixtures must not become semantic authority.

## Alternatives considered

Let frontend state mutate task/context truth.

## Decision

Backend owns snapshots and records versions per request.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Context builder must later adopt explicit reader/writer contracts.
