# LangGraph event-level orchestration

## Status

Implemented.

## Context

The graph should describe semantic state transitions, not every audio frame.

## Alternatives considered

Graph nodes for microphone callbacks and every PCM frame.

## Decision

Run context, inference, validation and commitment in one shared graph.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Real-time audio workers are separate and correlate through trace IDs.
