# Complete-turn inference

## Status

Implemented.

## Context

Gateway chat accepts stream=false; incremental prefill/cache reuse are not exposed.

## Alternatives considered

Pretend partial model output or KV cache state is available.

## Decision

Use bounded complete PCM WAV for understanding and separate realtime speech protocols.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Incremental prefill and neural cache paths remain unsupported.
