# Real-time audio outside LangGraph

## Status

Implemented, experimental.

## Context

Capture must remain independent of model inference and graph rendering.

## Alternatives considered

Serialize acquisition inside graph invocations.

## Decision

Use AudioWorklet and a bounded backend voice controller.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Throughput qualification and finalization race tests remain required.
