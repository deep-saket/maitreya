# Concurrency

AudioWorklet acquisition and PCM conversion run outside graph rendering. Browser level updates are sampled for display. The backend is authoritative; UI selection, replay cursors and waveform state cannot commit semantic turns.

## Semantic requests

`Engine` uses a per-session busy guard. Different sessions have separate request/configuration/context snapshots and request-local audio. A session cannot start another graph invocation while one is active. A closed session or invalid revision cannot commit. Cancellation aborts the local invocation; it does not prove that a remote Foundation worker has stopped computing.

## Continuous perception

The voice WebSocket receiver and controller are separate asynchronous activities. It accepts strict 40 ms frames with sequence/timestamp checks, keeps a bounded ingress queue, and processes VAD windows outside LangGraph. A pause starts an acoustic turn check without stopping ingress. Speech resumption invalidates pending finalization; a guard is checked again before semantic commitment. Buffer overflow fails explicitly. One live voice connection is tracked per session.

The automatic controller is experimental. Deterministic tests cover slow-worker cancellation and stale-result rejection, but target-runtime queue throughput and audio-watermark races need broader real-speech tests. Simulated playback events are not actual full-duplex or playback interruption support.

## Manual audio and telemetry

The manual audio socket separately accepts ordered bounded frames and an explicit `end_input`. The current manual browser control instead submits complete WAV over HTTP. Both discard incomplete audio on disconnect/cancel.

Telemetry uses another WebSocket and reads persisted ordered events. Visualization pause freezes only the local timeline; backend work continues. Reconnect resumes after the last applied global sequence. Duplicate/stale frontend events are rejected, live history is bounded, and historical traces are read from SQLite. Explicit gap announcements and pagination remain open.

SQLite operations are short synchronous sections in the event loop. Moving them to an owned serialized async worker and measuring instrumentation overhead are required before high-rate or long research runs. Preserve atomic commitment/outbox insertion and session/revision checks during that change.

Manual browser recording/upload and automatic calls now share an explicit capture-ownership signal. The parent playground blocks conflicting starts and session/model/context changes while manual capture or its request is active, while keeping its finish/cancel controls usable. This avoids two independent capture lifecycles competing for one conversation.

Outbox worker cancellation propagates through response generation. User revision/epoch cancellation affects the owned inference child and is recorded separately; service shutdown cannot turn unfinished delivery into an acknowledged terminal response. Reclaimed Redis batches advance the server-provided scan cursor, so exhausted earlier messages cannot indefinitely hide later pending work.
