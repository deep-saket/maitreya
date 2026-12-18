# Maitreya project rules

Read this file and `docs/implementation-status.md` before changing code. These rules apply to all subsequent work in this repository.

## Scope and delivery

- Build one offline-capable agent core; CLI and web call the same orchestration.
- Use only the Foundation gateway protocols in `/Users/saketm10/.codex/skills/use-foundation-models/SKILL.md` for inference. Read that skill before model work. Resolve model and deployment IDs at runtime; pin the selected deployment. Never use worker URLs or add external inference providers.
- Work in bounded milestones. Before a substantial change, record acceptance criteria, dependencies and the next verification step in the implementation ledger. Do not invent a calendar deadline; request one when scheduling matters.
- Finish working vertical slices. Never disguise placeholders, mocks or conceptual components as operational functionality.
- Record missing capabilities with priority, acceptance criteria and blockers. Revisit the highest-priority compatible item during subsequent work.
- Avoid unrelated changes. Preserve user edits and Git history. Do not push unless requested.

## Coding

- Follow `docs/coding-guidelines.md` and `docs/documentation-guidelines.md`.
- Typed Pydantic contracts own backend validation. TypeScript must compile in strict mode.
- One authoritative owner per state category. Commit only validated, current turn revisions. Keep transactional commitment and outbox insertion atomic.
- Never retain raw audio by default or checkpoint it. Never expose credentials, hidden reasoning, arbitrary shell/Python/SQL/filesystem interfaces.
- Keep audio callbacks bounded and independent of model inference and UI rendering.
- Export execution topology from the actual compiled LangGraph. Keep conceptual registry separate.
- No outbound telemetry, CDN assets, remote fonts or cloud dependencies during normal operation.
- Test state correctness, cancellation, ordering, privacy and error paths. Keep deterministic mocks separate from real model evidence.

## Documentation and handoff

- Update architecture, API contracts, ownership and the implementation ledger in the same change as behavior.
- Add an ADR for consequential architecture changes. Use source links and state what was actually verified.
- Report exact tests run and failures. Missing tests and unverified claims belong in the ledger.
- Do not claim the complete milestone is done while acceptance criteria remain open.
