# ADR0012: Optional authenticated ngrok access

Status: implemented and verified, 24 December 2026.

The studio originally accepted loopback Hosts and Origins only. The user requested temporary external UI access through ngrok. Publishing the unauthenticated development UI would also publish its saved history and mutation controls.

Decision: keep Uvicorn bound to loopback and expose only port 8000 through an HTTPS ngrok endpoint with enforced Basic Auth. One optional, validated `STUDIO_PUBLIC_ORIGIN` extends the same exact Host/Origin policy across HTTP and all three WebSocket routes. Reject insecure URLs, paths, credentials and wildcards at startup. Do not infer trust from forwarded headers or rewrite arbitrary Origins to localhost. Blank configuration preserves the local boundary.

Ngrok owns external authentication and TLS; Maitreya owns allowed studio Hosts/Origins and existing application state. Request inspection is disabled. Temporary login/policy files stay outside the repository with owner-only permissions. Foundation, Redis and worker endpoints are not exposed. Authenticated visitors receive the existing full studio controls; there is no read-only role.

Alternatives were wildcard Host/Origin access or unconditional proxy header rewriting. Both would weaken the explicit boundary unnecessarily. A separate app identity system is beyond this temporary sharing slice.

Consequences: external access depends on ngrok, Internet connectivity and the running local studio/DGX connection. Stop the tunnel to revoke outside access, and clear the public origin plus restart to restore loopback-only configuration. This is optional online sharing, not a new dependency for ordinary offline operation.

Implementation: [access policy](../../voice_agent/src/voice_agent/backend/security.py), [HTTP/WebSocket application](../../voice_agent/src/voice_agent/backend/app.py), [operation guide](../public-access.md). The [access regressions](../../voice_agent/tests/test_public_access.py) and authenticated public HTTP/WSS/browser checks passed; evidence and limitations are in the [ledger](../implementation-status.md). The edge authentication contract follows the [ngrok Basic Auth action](https://ngrok.com/docs/gateway/traffic-policy/actions/basic-auth).
