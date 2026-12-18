.PHONY: backend frontend serve build test frontend-test
backend:
	PYTHONPATH=voice_agent/src uv run --frozen uvicorn voice_agent.backend.app:app --host 127.0.0.1 --port 8000 --ws-max-size 6291456
frontend:
	npm run dev --prefix voice_agent/frontend
serve: backend
build:
	npm run build --prefix voice_agent/frontend
test:
	PYTHONPATH=voice_agent/src uv run --frozen pytest voice_agent/tests -q
frontend-test:
	npm test --prefix voice_agent/frontend

.PHONY: lint e2e
lint:
	.venv/bin/ruff check voice_agent/src voice_agent/tests scripts
	.venv/bin/ruff format --check voice_agent/src voice_agent/tests scripts
	npm run format:check --prefix voice_agent/frontend
e2e:
	npm run test:e2e --prefix voice_agent/frontend

.PHONY: contracts contracts-check
contracts:
	PYTHONPATH=voice_agent/src uv run --frozen python scripts/export_openapi.py
	voice_agent/frontend/node_modules/.bin/openapi-typescript docs/openapi.json -o voice_agent/frontend/src/generated/api.ts
	voice_agent/frontend/node_modules/.bin/prettier --write voice_agent/frontend/src/generated/api.ts
contracts-check:
	PYTHONPATH=voice_agent/src uv run --frozen python scripts/check_contracts.py
