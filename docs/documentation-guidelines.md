# Documentation guidelines

Documentation lives in this repository and is served directly by the studio. Do not maintain a duplicate UI documentation source.

- Start with current behavior and intended reader. Use short paragraphs, concrete contracts and runnable commands.
- Mark statements as implemented, proposed, unsupported or unverified. Never turn design intent into runtime claims.
- For each module document responsibility, authoritative state, readers/writers, input/output, failure/cancellation, persistence, extension points and tests.
- Record decisions as ADRs with context, alternatives, rationale, consequences and status.
- Link local source and official external references. Generate schemas from Pydantic via `/api/v1/contracts` and OpenAPI rather than manually duplicating field definitions.
- Keep a prioritized implementation ledger. Each missing feature needs acceptance criteria, prerequisites, verification and a status. Update it during every substantial change.
- Keep dated evidence in the implementation report. Deterministic fixtures are software tests, never accuracy benchmarks. Record hardware/runtime/model versions when evaluating real models.
- Never include secrets, raw private recordings or private model reasoning. Use synthetic examples for documentation.
- Keep setup self-contained: environment variables, frozen dependency install, startup, tests, offline behavior, limitations and troubleshooting.

## Change template

Problem → contract and ownership → implementation → verification → limitations and follow-up.

## Milestone discipline

Use acceptance gates instead of estimated completion claims. A deadline must come from the project owner. If scope cannot meet a deadline, identify the smallest honest deliverable and record deferred work.
