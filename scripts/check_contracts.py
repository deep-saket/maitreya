"""Fail when the version-controlled OpenAPI export diverges from the real API."""

import json
from pathlib import Path

from voice_agent.backend.app import app

root = Path(__file__).resolve().parents[1]
expected = json.loads((root / "docs/openapi.json").read_text())
if expected != app.openapi():
    raise SystemExit(
        "OpenAPI contracts changed. Run make contracts and review generated TypeScript."
    )
print("OpenAPI export matches the application.")
