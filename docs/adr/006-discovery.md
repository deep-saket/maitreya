# Runtime capability discovery

## Status

Implemented.

## Context

Deployment names and assignments can change.

## Alternatives considered

Hardcode model IDs, worker URLs or support inferred from names.

## Decision

Resolve registered models/deployments at request time and pin exact selections.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Registry readiness remains unknown worker reachability until a request succeeds.
