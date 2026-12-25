# Coding guidelines

These rules supplement AGENTS.md. They apply to future work as well as the initial studio.

1. Prefer small modules organized around one responsibility. Separate transport, gateway adapters, graph orchestration, contracts and storage. Split a file before unrelated responsibilities become intertwined.
2. Use descriptive names, explicit contracts and bounded resources. Avoid dynamic monkey-patching and broad compatibility fallbacks. Add dependencies only when their purpose is clear; commit lockfiles and use frozen installs.
3. Model inference goes exclusively through FoundationGateway. Registry readiness is `unknown` reachability until a real request succeeds. Never substitute models after errors. Do not infer modality support from model names.
4. Backend state is authoritative. Frontend caches render snapshots and ordered events; reject stale or duplicate events. Do not calculate semantic commitment in React.
5. Every async task needs an owner, cancellation behavior and bounded lifetime. Do not block audio capture on diagnostics, persistence inspection or graph rendering.
6. Catch errors at meaningful boundaries. Preserve a failed trace without committing semantic state. Never swallow worker failure as success.
7. Validate settings and uploads on the server. Gateway origins are server-only; off-loopback origins require HTTPS. The development service binds loopback and rejects other Host/Origin values by default. Explicit authenticated sharing may add one validated exact HTTPS `STUDIO_PUBLIC_ORIGIN`; retain the same HTTP/WebSocket guards, reject wildcards, and never trust forwarded headers to expand access.
8. Keep secrets in ignored configuration. Log content sparingly and redact credentials recursively. Never log audio or model chain-of-thought. Redaction is not a general anonymizer.
9. Test invariants, not implementation copies: atomic commit/outbox, no duplicate commit, no raw audio retention, schema rejection, disconnect abort, stale result rejection, isolated playground behavior and replay identity.
10. Before handoff: Python tests, strict TypeScript build, frontend tests and appropriate browser checks. Real-model tests are separate and explicitly labeled. Record what could not be verified.

## Review checklist

- Is there one owner and one implementation for the changed behavior?
- Are persistence and cancellation boundaries explicit?
- Can a failure produce misleading success, an unintended action or a privacy leak?
- Are public contracts, migration consequences and docs updated?
- Does the ledger describe all remaining limitations?
