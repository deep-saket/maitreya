# Module 1 architecture

## Input paths

All paths converge on the shared `Engine` semantic contract in [core.py](../voice_agent/src/voice_agent/core.py). The studio does not generate a conversational answer or execute a task.

- Text enters the context/inference path directly. Its trace explicitly records VAD and acoustic turn-detection bypasses.
- Manual microphone capture uses an AudioWorklet, explicit device-rate conversion to 16 kHz mono PCM16, a bounded buffer and an explicit stop boundary. The frontend submits complete WAV through HTTP. Uploaded PCM WAV uses the same contract.
- An experimental automatic call keeps the browser connection open across accepted turns. It transmits ordered 40 ms PCM frames to the separate voice controller and continues listening after commitment.

No input path fabricates a transcript or assistant audio. Browser microphone level is measured locally; VAD probability is unavailable when the selected gateway response exposes intervals without probabilities.

Hearing snapshots extract an objective and optional heard fragment. Response speech is composed by Module 3 from that meaning and actual conversation/task context; it is not part of Module 1's hearing prompt. Calls can process chunks without recording. The controller retains its existing quiet-gap, revision and interruption authority. See [the response-owned speech decision](adr/0013-response-owned-early-speech.md).

The backend remains bound to loopback. Optional [authenticated ngrok sharing](public-access.md) forwards only the studio port and uses one validated `STUDIO_PUBLIC_ORIGIN` for HTTP and all WebSocket guards. The browser uses the same public origin and WSS; the existing capture/controller/graph paths remain shared. Ngrok owns external authentication, while Foundation and Redis stay private.

## Automatic voice controller

[voice.py](../voice_agent/src/voice_agent/voice.py) runs outside LangGraph. It owns the ingress queue, VAD window, pre-roll/active-turn buffers, pause state, pending finalization and revision guard. It selects exact Foundation VAD, acoustic turn and understanding deployments. VAD intervals establish speech activity; a configured pause triggers an acoustic turn check. A qualifying complete signal requests semantic understanding. Detected speech resumption invalidates pending uncommitted work.

The queue and turn duration are bounded. Invalid order or excessive backlog aborts instead of silently dropping frames. Manual stop, automatic acoustic completion and simulated playback remain distinguishable events. The simulated playback control only tests event behavior; there is no operational assistant playback pipeline.

Deterministic tests exercise multiple accepted turns, backlog rejection, stale guards and speech-resumption cancellation. Real speech endpoint quality, throughput and finalization-watermark races still require target-runtime qualification. Registry readiness alone does not establish these properties.

## Graph and persistence boundary

The actual graph is context → infer → validate → commit, with conditional failure edges after inference and validation. Pydantic validates the semantic and committed records. The commit node checks session/revision authority and atomically inserts the unique turn and pending outbox event. The outbox has no downstream consumer yet. Context snapshots are empty or controlled fixture copies.

VAD, acquisition and acoustic endpointing are not shown as actual LangGraph nodes merely to fill the graph. The compiled graph export and conceptual registry remain separate. Encoder tensors, incremental prefill and KV cache handles are unavailable through this adapter and are shown accordingly.

## Extension boundary

Extend the existing controller and shared graph rather than adding another semantic pipeline. Before expanding agent behavior, close the real-audio acceptance gates in [implementation-status.md](implementation-status.md). Context Recorder/Builder, workflow selection, permissioned tools, dialogue, reply coordination, TTS and playback remain separate planned modules.

Automatic endpointing uses a short VAD pause plus a pinned acoustic detector as the fast path. If that check is unsure, unavailable or exceeds three seconds, a longer VAD pause admits one compact semantic check on the same revision. Spoken input can resume and invalidate either check. Raw voice audio is not persisted by this policy.


Automatic final audio interpretation uses a compact schema and short published dialogue context. It is bounded to 12 seconds per call (or the configured timeout if lower); timeout aborts the candidate without automatic retry, and the microphone stays open. Long-pause confirmation retains its separately versioned profile.
