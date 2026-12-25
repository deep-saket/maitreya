# Saved voice latency reporting

`scripts/voice_latency_report.py` reads exported call-detail JSON and reports separate observed-pause-to-acknowledgment, useful answer prefix, final reply PCM, final server stream completion and browser completion receipt timings. It runs no inference and accesses no audio. It does not reinterpret the old replay runner's single `first_reply_pcm_s` field as missing acknowledgment/prefix measurements.

Export `GET /api/v1/calls/{id}` into a JSON file using the local UI/API, then run:

```sh
.venv/bin/python scripts/voice_latency_report.py /private/tmp/call-detail.json --output /private/tmp/voice-latency.json
```

Multiple JSON files, a JSON array of detailed calls or `-` for standard input are accepted. Call-list summaries and the older replay JSONL rows are rejected because their original timing events are absent. Empty calls/turns, failed stages, rejected candidates and unavailable timings remain visible instead of becoming successful samples.

Observations are separated by call, turn and recorded revision. Unknown revisions retain their events but do not contribute valid latency samples. Final reply timing requires a committed turn in that group; ephemeral clarification audio does not become a final answer. Stream/browser completion is matched to the final playback ID when recorded; older data without an ID is explicitly weaker correlation. Interrupted browser playback is not completion. `chunk_id` is included when the source event supplies it.

The baseline is the first recorded `PAUSE_CANDIDATE` for that group, **not acoustic end-of-speech**. `at_ms` is the saved call-relative event offset. PCM timing is server output timing; a browser completion report is received by the server and does not measure physical audibility. Negative, absent or nonfinite intervals remain missing/invalid with reasons.

The report always gives available/missing counts. Median/p95 remain null below 20 valid observations for a metric. At/above that threshold, linearly interpolated quantiles describe the supplied observations only; they do not establish representative latency, causality, or a performance guarantee. Use matched inputs, deployments and settings before comparisons. Real DGX and natural microphone/speaker qualification are still separate gates.

Verification: [focused regressions](../../voice_agent/tests/test_voice_latency_report.py) cover revision separation, interim versus final timing, absent/invalid events, playback correlation and the sample threshold. The implementation source is [the reporting script](../../scripts/voice_latency_report.py).
