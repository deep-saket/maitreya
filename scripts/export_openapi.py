"""Export the application's actual OpenAPI schema without starting a runtime."""

import json
from pathlib import Path

from voice_agent.backend.app import app

if __name__ == "__main__":
    destination = Path(__file__).resolve().parents[1] / "docs/openapi.json"
    destination.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
