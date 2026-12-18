# Evaluation

No ATF implementation or labeled dataset existed in the empty repository. The native ATF-style runner in `backend/evaluation.py` now runs a versioned three-case synthetic-text suite through the shared Engine, selecting an exact Foundation deployment. Each case receives a fresh isolated session and a fixed configuration snapshot.

The suite checks explicit entity values, constraint/correction/intent fragments, ambiguity presence, valid graph traversal, unique commitment, inference success and no raw-audio retention. Every result contains expected/observed checks, actual semantic output, model provenance and a trace link. The runner persists partial results, labels failures, measures request latency and calculates sample quantiles. The UI provides dataset/run/model selection, case/status filtering, trace drill-down and JSON/CSV export.

These lexical fixture checks are sanity checks, not semantic benchmark accuracy. Three cases do not establish stable p50/p95 estimates. No VAD/endpoint accuracy, real restart resilience or instrumentation-overhead score is invented. Those dimensions need labeled datasets and separate evaluators.

Deterministic Python/browser tests replace the gateway only in test applications. They exercise software correctness and do not appear as real inference results. Explicit real model evidence is recorded separately by `scripts/smoke_gateway.py` in `model-smoke-results.json`.

Endpoints: GET /api/v1/evaluation-datasets, GET/POST /api/v1/evaluations, GET /api/v1/evaluations/{id}, GET /api/v1/evaluations/{id}/export?format=json|csv. All evaluation calls share the production Engine; there is no second agent implementation.
