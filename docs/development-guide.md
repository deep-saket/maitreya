# Development guide

Maitreya is a local research studio for semantic understanding, read-only tasks and text responses. This repository started empty; there was no earlier Python agent or ATF framework to integrate. One shared Engine now backs FastAPI and the CLI.

## Installation

Python 3.11+ and Node 22.12+ are required. Python dependencies are locked in `uv.lock`; browser dependencies in `voice_agent/frontend/package-lock.json`.

```sh
uv sync --frozen
npx --yes npm@11 ci --prefix voice_agent/frontend
# For a fresh installation only (preserve an existing .env):
cp -n .env.example .env
# Edit .env locally. Never commit the gateway key.
npm run build --prefix voice_agent/frontend
```

Use npm 11 for dependency installation: npm 10 encountered an optional-peer resolver crash during setup. The lockfile pins the installed package graph. Playwright browser tests additionally require `npx --prefix voice_agent/frontend playwright install chromium` (download once, then run locally).

The gateway must already be running or reachable over an existing authorized tunnel. Set FOUNDATION_GATEWAY_URL to its origin, such as http://127.0.0.1:18000. Set LLM_PLATFORM_API_KEY if authentication is enabled. Do not append /v1. Remote gateways require HTTPS. No worker setup is performed.

## Start

```sh
make serve
```

Open http://127.0.0.1:8000 after the frontend build. During frontend development run `make backend` and `make frontend` in separate terminals; open http://127.0.0.1:5173. Restart the backend after building frontend assets for the first time or changing gateway configuration.

For explicitly requested external access, use the [authenticated ngrok setup](public-access.md). The backend stays on loopback; `STUDIO_PUBLIC_ORIGIN` permits one exact HTTPS studio origin behind the authenticated tunnel. Normal operation needs no public tunnel.

```sh
make test
make frontend-test
make build
make lint
make e2e
PYTHONPATH=voice_agent/src uv run --frozen python -m voice_agent.cli "Book a train tomorrow"
```

Microphone capture requires localhost or HTTPS, permission, Web Audio and AudioWorklet support. It explicitly resamples device audio to 16 kHz mono PCM16. Uploads must already be mono PCM16 WAV at 16 kHz and at most 30 seconds / 4 MiB. Ordinary microphone and uploaded audio are discarded after processing. Sessions & Replay has a separate bounded fixture store that retains only explicitly approved evaluation recordings.

## Coordination and new studio tools

Normal coordination uses Redis. With Docker already running, start the supplied loopback service:

```sh
docker compose up -d redis
make serve
```

Alternatively point STUDIO_REDIS_URL at an existing authorized local Redis. Service availability is checked live in the playground. The 18 December review found local Redis running; earlier reports of its unavailability are historical. Without Redis, SQLite commitment succeeds but task dispatch stays pending and degraded status is visible. Explicitly select `inprocess` in Settings for standalone operation using the same outbox consumer. STUDIO_EVENT_TRANSPORT sets the initial default for a fresh database; persisted Settings take precedence thereafter.

Agent Playground discovers compatible role IDs at runtime and uses a saved selection or a uniquely compatible deployment. Ambiguous or unavailable roles block capture with a visible reason. Advanced voice configuration exposes exact audio/VAD/turn selections; Settings owns the text-response configuration. VAD and turn detection both call Foundation APIs. No local embedded or replacement model is introduced. Restore the configured Foundation gateway before expecting new inference.

Knowledge Catalogue exposes the exact imported seed, paper references, matching and derived-version experiments. Capability Registry enables individual read-only handlers. Task Manager shows durable lifecycle/results. Prompt Studio edits immutable drafts, tests in isolation, activates and rolls back profiles. Redis Explorer and SQLite Inspector show allowlisted actual records. The plugin, provisional snapshots and engagement policy have separate settings; snapshots and engagement default off.

## Offline operation

All frontend assets are installed locally and served locally. No fonts or CDN calls are required. Model inference uses only the Foundation gateway. The full system is offline only if that gateway and its workers are reachable without Internet. Installation requires package registry access or a pre-populated package cache. No external observability service is configured.

## Current limitations

Read [implementation-status.md](implementation-status.md) before extending the project. Manual capture uses explicit boundaries; the automatic call adds bounded PCM streaming, VAD, acoustic endpoint checks and revision invalidation. That controller remains experimental until qualified against real speech and target-runtime throughput. Actual playback interruption, labeled benchmark datasets, retention cleanup and several advanced inspector controls remain open. A native synthetic-text fixture evaluator and explicitly approved retained-audio replay are implemented. Read-only research tasks and conversational text are implemented. Enterprise tools, personal memory, TTS and actual speech playback remain future work. Registry readiness does not establish worker reachability.

For a manual input, select one compatible Foundation understanding deployment and a compatible text-response deployment (the configured Gemma endpoint). For an automatic call, use the readiness-checked voice profile; resolve ambiguous VAD/turn choices in advanced configuration. Settings changes apply to subsequent requests; restart or end an existing call to obtain a fresh call configuration snapshot. End/cancel discards incomplete audio.

## Troubleshooting

- Gateway authentication failure: edit .env and restart the backend.
- No compatible deployment: run diagnostics and select one ready deployment with the exact capability and modalities.
- Model schema failure: inspect the trace; no semantic state is committed.
- Microphone denied: enable permission in your browser, then retry; upload PCM WAV as an alternative.
- Missing UI: run the frontend build and restart the backend.
- No ordinary audio replay: raw live input is not retained. Explicitly approve storing a research recording in Sessions & Replay to enable original-input playback and a new execution.

## Using the voice playground

The normal page contains Connection, Talk to the agent, Assistant conversation and Live activity. Click Start talking after model/coordination checks pass. Speak, pause, and read the text response while inspecting the same session's actual events. Live activity pause freezes only the display. Assistant audio output remains unavailable.

Typed input, uploads, manual turn recording and context fixtures are under the collapsed developer tools. Any already-enabled fixture is disclosed on the main page and can be explicitly removed. Manual capture/request ownership blocks conflicting automatic starts and settings/session changes until it finishes or is cancelled. Stop & process and Cancel remain available to release that ownership. Leaving the page ends microphone capture; use same-page activity to inspect a running call.

Readiness distinguishes gateway discovery, registry compatibility and operation-specific successful inference. A reachable studio or telemetry connection does not establish DGX inference. The normal runtime keeps model execution on the configured Foundation gateway. See [the latest review](review-release-2026-12-18.md) for current live-check limitations.
