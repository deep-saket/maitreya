# Direct audio understanding

## Status

Implemented.

## Context

Avoid imposing an ASR cascade when the deployed chat model accepts audio.

## Alternatives considered

A separate transcription then text-only understanding cascade.

## Decision

Use direct audio through the Foundation gateway after checking exact modalities.

## Rationale

Keep one inspectable, bounded, offline-capable core with honest observable contracts.

## Consequences

Audio semantics depend on the deployed worker; transcription remains optional, not an invented transcript.
