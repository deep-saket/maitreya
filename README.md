# Maitreya · Voice Agent Development Studio

Local FastAPI / LangGraph / Redis / SQLite backend and React / TypeScript research console. All model inference uses the Foundation gateway through one adapter. No independent CLI or UI agent implementation.

Start with [Development guide](docs/development-guide.md), [Implementation status](docs/implementation-status.md), and [Project rules](AGENTS.md).

```sh
uv sync --frozen
npx --yes npm@11 ci --prefix voice_agent/frontend
# Configure .env using .env.example
make build
make serve
```

Open http://127.0.0.1:8000. Read the implementation ledger for supported behavior and remaining work. Model inventory is discovered at runtime; no deployment IDs are hardcoded.

See the [latest review and release report](docs/review-release-2026-12-18.md) for current checks and service availability, and the [task and conversation report](docs/implementation-report-streaming-tasks.md) for milestone details. The [initial studio report](docs/implementation-report.md) preserves historical Foundation smoke evidence. Redis is the default transport; start it with `docker compose up -d redis` or deliberately select `inprocess` in Settings.
