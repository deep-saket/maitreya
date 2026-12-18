# Persisted ordered observability

## Status

Implemented, partial depth.

## Context

Debugging needs real historical data rather than inferred log strings.

## Alternatives considered

Fabricated execution graphs, synthetic operational dashboards or external telemetry.

## Decision

Persist typed events, snapshots and diffs; export actual graph; stream ordered events.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Nested spans, recursive diffs, pagination and overhead benchmarks remain open.
