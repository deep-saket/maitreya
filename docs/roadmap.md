# Roadmap and delivery discipline

The implementation ledger is the authoritative work queue. There is no agreed calendar deadline yet. Do not turn estimated dates into commitments without the project owner's input.

For each work session: read AGENTS.md and implementation-status.md; select the smallest complete acceptance gate; state what evidence will close it; implement and verify; update documentation and the ledger. Keep unknowns and blockers visible.

Next milestone: qualify automatic perception against real speech on the target offline runtime. Acceptance requires multi-turn capture, long-pause and correction cases, restart/disconnect behavior, no raw audio persistence, no duplicate/stale commitment, bounded backlog and measured latency. The read-only task/text-response slice is now implemented and deterministically tested. Its live Foundation/Redis qualification remains open alongside perception qualification.

Future milestones are full personal context management, permissioned enterprise task graphs/tools, speech generation/playback and independent reminders. Bounded session context and text reply coordination already execute in the current slice. Each remains a distinct module, with source contracts and executable tests. Do not make future code merely to fill dashboard panels.
