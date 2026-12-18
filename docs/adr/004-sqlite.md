# SQLite persistence

## Status

Implemented.

## Context

A local single-user research console needs durable records without another service.

## Alternatives considered

PostgreSQL or in-memory-only records.

## Decision

Use WAL, foreign keys and atomic commit/outbox insertion.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Synchronous writes are a scaling limit; migrations and an async storage worker are next.
