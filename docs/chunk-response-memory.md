# Chunk responses and conversation memory

The agent can prepare a short useful answer from a clearly understood chunk while the user continues speaking. A suitable quiet gap permits playback; final turn completion is not a prerequisite for that early speech. The full request is committed only after final understanding passes validation. A pause alone cannot create a task.

```mermaid
flowchart LR
    C[New speech chunk] --> U[Update current understanding]
    M[Bounded conversation memory] --> U
    U --> R[Propose useful speech]
    M --> R
    U --> W[Route supported work]
    W --> R
    R --> Q{Quiet gap and still current?}
    Q -->|Yes| S[Speak prepared response]
    Q -->|No| L[Keep listening or discard stale speech]
```

For example, a clear “What is LoRA?” can support “LoRA stands for Low-Rank Adaptation.” at the next eligible pause. A source-specific question can start a supported read-only lookup and speak its actual progress; source claims require a validated result. If new speech changes the question, old speech is cancelled. A final answer can continue from an exact opening already confirmed rendered by the browser.

## Where memory is used

| Memory | Owner and use | Boundaries |
|---|---|---|
| Current spoken request | The draft coordinator retains the accepted objective and previous heard fragment. Chunk understanding uses them to integrate the next audio slice and preserve corrections. | One rolling semantic draft per current turn; not a transcript or every historical chunk |
| Conversation dialogue | `SessionContextProvider` derives earlier published user/assistant exchanges from this session. Chunk understanding uses it for references; early/final response writers use it for continuity. | Configured bounded history; compact hearing/early views take at most four messages, 320/480 characters each |
| Work and evidence | Existing task/result and handoff owners supply actual progress and validated source content to the response layer. | Same-session scope; a draft cannot create a durable task or invent a completed action |
| What was spoken | The speaker validates browser rendered-phrase receipts. Interrupted assistant dialogue uses confirmed rendered text in compact voice context. | Generated or scheduled audio does not prove playback; receipts do not prove physical audibility |

The [shared compact projection](../voice_agent/src/voice_agent/conversation.py) selects only user/assistant text and redacts credentials. The [provisional callback](../voice_agent/src/voice_agent/backend/app.py) supplies `recent_exchange` alongside the rolling draft. The [Foundation adapter](../voice_agent/src/voice_agent/foundation.py) uses the same projection for final/pause understanding, and the [early planner](../voice_agent/src/voice_agent/response/early.py) uses it when composing a response. Prompt guidance instructs the model to resolve only uniquely clear references; it must not turn old requests into new objectives or guess an unfinished question.

## Limits and verification

There is no cross-call personal memory. Normal new Calls create a fresh session; saved call history is not automatically injected into another call. A full semantic chunk-history window, user profile and native model cache are not implemented. Raw audio remains unretained by default.

The memory follow-up is verified separately from live model accuracy. Deterministic tests cover actual callback wiring, same-session isolation, bounded/redacted projection, interrupted playback and additive custom prompt guidance. Real Gemma reference-resolution quality and the remaining DGX latency/interpretation failures still require the [live acceptance gate](review-progressive-response-2026-12-25.md). See the [implementation ledger](implementation-status.md) for final check results.

27 December verification: 307 backend tests, 15 frontend tests and 19 browser scenarios passed, along with strict build, lint/format and OpenAPI checks. The [live spot check](experiments/chunk-memory-diagnostic-2026-12-27.json) could not pass gateway discovery, so no audio was synthesized or inference run. This verifies the context wiring, not real-model follow-up accuracy or latency.
