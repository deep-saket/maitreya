# Reviewed release — 18 December 2026

The user's current voice, provisional-draft, hybrid endpointing, conversation, routing and DGX-only changes were preserved and reviewed. This release adds focused corrections with regression coverage. It does not promote another model or replace historical evidence with fixture output.

## Corrections

- Manual recording/upload now reports capture/request ownership to the parent playground. Automatic voice, typed submission and session/model/context changes cannot overlap it; its finish/cancel controls remain usable. Duplicate debugger jump controls were removed.
- VAD results require typed finite intervals satisfying 0 ≤ start < end ≤ submitted WAV duration. Malformed responses fail closed, invalidate cached selection and do not mark inference verified. A zero-rate WAV header is rejected before duration calculation.
- Cancellation of the owning response/graph worker propagates and leaves the response recoverable under the same identity. User epoch cancellation of only the inference child still produces the intended terminal cancellation.
- Unexpected delivery/consumer exceptions exhaust the same five-attempt durable budget as expected transport errors. Reclaim scans advance the Redis cursor so exhausted earlier messages cannot starve later pending work; Redis/group recreation resets it.

These changes preserve the existing real compiled graphs, SQL authority/outbox atomicity, immutable catalogue/prompt versions, exact Foundation pinning, bounded raw-audio lifetime, DGX-only inference policy, hybrid acoustic/semantic checks and current text response behavior. No new inference provider, worker, model fallback or speech playback was introduced.

## Fresh verification

| Check | Result |
|---|---|
| PYTHONPATH=voice_agent/src .venv/bin/pytest voice_agent/tests -q | 121 passed, 11.76 s |
| npm test --prefix voice_agent/frontend | 12 passed across 4 files |
| npm run test:e2e --prefix voice_agent/frontend | 14 passed, 19.4 s |
| npm run build --prefix voice_agent/frontend | Strict TypeScript and production Vite build passed |
| make lint | Ruff lint/format and Prettier passed |
| scripts/check_contracts.py | OpenAPI export matches actual API |
| scripts/probe_redis_recovery.py | Real Redis 7.4.12 disposable restart/reclaim passed; two offline commits recovered, zero duplicate executions/results, stale response fenced, latest projections restored |
| Publication hygiene | Configured credentials absent from nonignored source; local document links valid; raw runtime SQLite/.env/dependencies/build/test artifacts excluded |

The browser uses explicitly labeled deterministic model fixtures and temporary storage. The Redis test uses the real Redis protocol/server but deterministic inference. Neither establishes new live DGX model quality. The manual-versus-automatic browser regression verifies that Start talking, New session, typed submission and model changes are blocked during recording and re-enabled after cancellation. Added backend cases cover malformed VAD, valid silence, zero-rate audio, shutdown redelivery, retry exhaustion and reclaim progress.

## Current live-service check

The normal Mac studio responded successfully with SQLite and Redis available and zero active calls. The configured Foundation origin was not listening, so authenticated health/inventory discovery could not complete. A noninteractive SSH check reached the supplied DGX host but its available key was rejected with Permission denied. No remote command or new model call ran, and no SSH access policy, model placement or worker was changed. Current gateway/role readiness remains explicitly unavailable. The earlier controlled DGX results in the user's [closure report](requirements-closure-2026-12-18.md) and [conversation audit](voice-conversation-audit-2026-12-18.md) remain dated historical evidence.

Broader natural microphone, noisy-room, sustained latency and worker-side cancellation qualification remain open. Assistant speech, native incremental decoding, enterprise writes and full personal memory are outside the implemented slice. Current scripts keep real DGX inference separate from local fixture checks.

## Publication and maintenance

The initial local and remote Git histories are reconciled without force-push; all user source and reports are preserved. Credentials, runtime databases, retained evaluation recordings, dependencies and build artifacts stay local. Use [project rules](../AGENTS.md), [coding guidelines](coding-guidelines.md), [ownership](state-ownership.md), [concurrency](concurrency.md) and [development guide](development-guide.md) for subsequent work. Keep the gateway connection/live qualification gate separate from implementation/test completion.
