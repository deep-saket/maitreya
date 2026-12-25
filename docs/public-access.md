# Temporary external access

Maitreya can be shared through an authenticated HTTPS ngrok tunnel. The backend continues to bind `127.0.0.1:8000`; only the studio port is forwarded. Foundation port 18000, Redis and model-worker ports remain private. This optional transport requires Internet access and does not change normal local operation.

Authenticated visitors can use the full studio, including saved calls, development tools and settings. There is no separate read-only visitor role. Share access only with people who should have those controls.

## Configuration and startup

Install and authenticate the ngrok agent separately. The current local installation already has an authenticated agent configuration. Protect the whole endpoint with the [ngrok Basic Auth action](https://ngrok.com/docs/gateway/traffic-policy/actions/basic-auth), including API and WebSocket paths. Store its traffic-policy file outside the repository with owner-only permissions.

The temporary setup uses these owner-only files under `/private/tmp/maitreya-ngrok/`:

| File | Purpose |
|---|---|
| `access.json` | Public URL, username `maitreya` and generated password |
| `traffic-policy.json` | Enforced Basic Auth credentials for the tunnel |

The directory is mode 0700 and both files are mode 0600. These are temporary operational files, not project configuration or documentation. Do not copy their passwords or the ngrok agent token into source, URLs or logs.

Start the tunnel using its protected policy:

```sh
ngrok http http://127.0.0.1:8000 --inspect=false --traffic-policy-file /private/tmp/maitreya-ngrok/traffic-policy.json
```

Set `STUDIO_PUBLIC_ORIGIN` in the ignored project `.env` to the exact assigned HTTPS origin, such as `https://example.ngrok-free.app`, then restart the idle backend. The value must contain no path, query, fragment, user credentials or wildcard. Blank or absent keeps loopback access only. A trailing root slash is normalized. A changed ngrok URL requires updating this value and restarting again.

The [access policy](../voice_agent/src/voice_agent/backend/security.py) validates configuration at startup. HTTP and all three WebSocket routes accept the configured public Host and exact Origin alongside existing loopback access. Forwarded headers do not add trusted origins. Ngrok owns authentication; the backend origin allowlist does not replace it.

## Use and stop

Open the URL in `access.json` and enter its username and password when prompted. A free ngrok endpoint may show a Visit Site interstitial. Automated checks can send `ngrok-skip-browser-warning: true` to bypass that page; the header does not bypass authentication. HTTPS enables browser microphone permission, and the existing frontend uses WSS for live connections.

Keep the Mac awake, the studio process running and the authenticated DGX SSH master/tunnel available for inference. The current sessions are `maitreya-reviewed` for the studio and `maitreya-ngrok` for ngrok. The public URL remains usable only while the tunnel and its upstream service remain available.

Stop external access without stopping the local studio:

```sh
tmux kill-session -t maitreya-ngrok
```

To remove public-origin permission as well, clear `STUDIO_PUBLIC_ORIGIN` in `.env` and restart the backend when no call is active. Remove the temporary credential files once the sharing session is finished. Request inspection is disabled with `--inspect=false` to avoid retaining studio request bodies in ngrok's local inspector.

## Verification

Verified 24 December 2026: 25 focused access regressions and the full 229-test Python suite passed. Public HTTP rejected missing/wrong passwords with 401, served the authenticated page/API with 200, and rejected a foreign-Origin mutation with 403. Public telemetry WSS received a snapshot with valid credentials and rejected missing credentials/foreign Origins. Chromium loaded the external Calls UI with zero page errors, a real telemetry snapshot and secure microphone/AudioWorklet APIs available. Local health/Redis and DGX registry readiness remained healthy. Inspection was confirmed disabled; credentials and policy permissions were checked. See the [implementation ledger](implementation-status.md) for executed checks and initial test-tool/restart issues. This transport check did not start microphone capture or perform new model inference.
