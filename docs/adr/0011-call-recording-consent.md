# ADR0011: Separate call history from microphone recording

Status: implemented and deterministically verified.

The chat-first UI initially treated archiving a call as permission to retain microphone PCM. Project rules require raw audio off by default. Text/event history and replayable recordings need independent decisions.

Decision: archive_call creates metadata/history; retain_call is a separate explicit input-audio opt-in. The UI checkbox defaults off. Metadata-only completion stores accurate received duration and NULL PCM, supplies no listener recorder and does not force partial inference. Existing retain_call clients remain compatible. Synthesized output remains transient.

Consequences: default calls are inspectable but have no input playback. Exact listener audio exists only for explicitly recorded invocations; historical gaps are never reconstructed. Scoped deletion continues to remove approved audio and derivative records, and client caches discard deleted views. Aggregate recording quotas and retention pruning remain separate ledger work.

Verified by metadata-only API/privacy tests, explicit recording/scoped deletion tests and browser consent tests.
